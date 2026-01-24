import streamlit as st
import json
import subprocess
import os
import signal
import threading
import time
import requests
from datetime import datetime

# Page config
st.set_page_config(
    page_title="Stock Alert Dashboard",
    page_icon="🔔",
    layout="wide"
)

PRODUCTS_FILE = "products.json"
BOT_PID_FILE = "bot.pid"
CONFIG_FILE = "config.json"
TRIGGER_CHECK_FILE = "trigger_check.flag"

# Initialize files
if not os.path.exists(PRODUCTS_FILE):
    with open(PRODUCTS_FILE, 'w') as f:
        json.dump([], f)

if not os.path.exists(CONFIG_FILE):
    default_config = {
        "telegram_bot_token": "8501638991:AAFoiFtWzChrjtLpOvwH0iXYpSfRxp4IMA0",
        "telegram_chat_id": "5067314912",
        "check_interval": 300
    }
    with open(CONFIG_FILE, 'w') as f:
        json.dump(default_config, f, indent=2)


def load_products():
    """Load products from JSON file - preserve all products"""
    try:
        with open(PRODUCTS_FILE, 'r') as f:
            products = json.load(f)
            if not isinstance(products, list):
                return []
            return products
    except FileNotFoundError:
        # File doesn't exist - create empty list but don't overwrite if bot is running
        return []
    except json.JSONDecodeError:
        st.error("⚠️ products.json is corrupted. Please check the file.")
        return []
    except Exception as e:
        st.error(f"Error loading products: {e}")
        return []


def save_products(products):
    """Save products to JSON file - atomic write to prevent corruption"""
    import tempfile
    import shutil
    
    # Write to temp file first, then rename (atomic operation)
    temp_file = PRODUCTS_FILE + ".tmp"
    try:
        with open(temp_file, 'w') as f:
            json.dump(products, f, indent=2)
        # Atomic rename (works on most systems)
        if os.path.exists(PRODUCTS_FILE):
            os.replace(temp_file, PRODUCTS_FILE)
        else:
            shutil.move(temp_file, PRODUCTS_FILE)
    except Exception as e:
        # Fallback to direct write
        if os.path.exists(temp_file):
            os.remove(temp_file)
        with open(PRODUCTS_FILE, 'w') as f:
            json.dump(products, f, indent=2)


def load_config():
    """Load config from JSON file"""
    try:
        with open(CONFIG_FILE, 'r') as f:
            return json.load(f)
    except:
        return {
            "telegram_bot_token": "",
            "telegram_chat_id": "",
            "check_interval": 300
        }


def save_config(config):
    """Save config to JSON file"""
    with open(CONFIG_FILE, 'w') as f:
        json.dump(config, f, indent=2)


def trigger_immediate_check():
    """Trigger bot to check products immediately"""
    try:
        with open(TRIGGER_CHECK_FILE, 'w') as f:
            f.write(str(time.time()))
        return True
    except:
        return False

def is_bot_running():
    """Check if bot is currently running using PID file (persistent across reruns)"""
    if not os.path.exists(BOT_PID_FILE):
        return False
    
    try:
        with open(BOT_PID_FILE, 'r') as f:
            pid = int(f.read().strip())
        
        # Check if process is still running
        try:
            os.kill(pid, 0)  # Signal 0 just checks if process exists
            return True
        except (OSError, ProcessLookupError):
            # Process doesn't exist, remove stale PID file
            try:
                os.remove(BOT_PID_FILE)
            except:
                pass
            return False
    except (ValueError, FileNotFoundError):
        return False

def start_bot():
    """Start the bot in background subprocess"""
    if is_bot_running():
        return False, "Bot is already running!"
    
    try:
        # Stop any existing process (cleanup)
        if os.path.exists(BOT_PID_FILE):
            try:
                with open(BOT_PID_FILE, 'r') as f:
                    old_pid = int(f.read().strip())
                    os.kill(old_pid, signal.SIGTERM)
                os.remove(BOT_PID_FILE)
            except:
                pass
        
        # Start new bot process - use detach to survive reruns
        if os.name == 'nt':  # Windows
            process = subprocess.Popen(['python', 'bot.py'], 
                                     stdout=subprocess.PIPE, 
                                     stderr=subprocess.PIPE,
                                     creationflags=subprocess.CREATE_NEW_PROCESS_GROUP)
        else:  # Unix/Linux
            process = subprocess.Popen(['python', 'bot.py'], 
                                     stdout=subprocess.PIPE, 
                                     stderr=subprocess.PIPE,
                                     start_new_session=True)
        
        # Save PID to file (persistent across reruns)
        with open(BOT_PID_FILE, 'w') as f:
            f.write(str(process.pid))
        
        # Trigger immediate check
        trigger_immediate_check()
        
        return True, "Bot started successfully!"
    except Exception as e:
        if os.path.exists(BOT_PID_FILE):
            try:
                os.remove(BOT_PID_FILE)
            except:
                pass
        return False, f"Error starting bot: {str(e)}"

def stop_bot():
    """Stop the running bot"""
    if not is_bot_running():
        return False, "Bot is not running!"
    
    try:
        with open(BOT_PID_FILE, 'r') as f:
            pid = int(f.read().strip())
        
        # Terminate the process
        try:
            os.kill(pid, signal.SIGTERM)
        except ProcessLookupError:
            pass  # Process already dead
        
        # Remove PID file
        if os.path.exists(BOT_PID_FILE):
            os.remove(BOT_PID_FILE)
        
        return True, "Bot stopped successfully!"
    except Exception as e:
        if os.path.exists(BOT_PID_FILE):
            try:
                os.remove(BOT_PID_FILE)
            except:
                pass
        return False, f"Error stopping bot: {str(e)}"


# Aggressive keep-alive mechanism for Streamlit Cloud
# This prevents the app from sleeping by continuously pinging and refreshing
def keep_alive_ping():
    """Keep Streamlit app alive by making periodic requests"""
    while True:
        try:
            time.sleep(120)  # Every 2 minutes (before 3 min timeout)
            # Make requests to multiple services to keep app alive
            try:
                requests.get("https://httpbin.org/get", timeout=5)
            except:
                pass
            try:
                requests.get("https://www.google.com", timeout=5)
            except:
                pass
            try:
                requests.get("https://api.github.com", timeout=5)
            except:
                pass
        except:
            pass

# Start keep-alive ping thread in background
if 'keep_alive_started' not in st.session_state:
    keep_alive_thread = threading.Thread(target=keep_alive_ping, daemon=True)
    keep_alive_thread.start()
    st.session_state.keep_alive_started = True

# Continuous auto-refresh to keep Streamlit session alive
# This is the KEY mechanism to prevent sleep
if 'last_keepalive_refresh' not in st.session_state:
    st.session_state.last_keepalive_refresh = time.time()

# Auto-refresh every 2 minutes to keep session active
elapsed_since_refresh = time.time() - st.session_state.last_keepalive_refresh
if elapsed_since_refresh > 120:  # 2 minutes
    st.session_state.last_keepalive_refresh = time.time()
    # Silent refresh to keep app alive
    try:
        st.rerun()
    except:
        pass

# Main Dashboard
st.title("🔔 Stock Alert Dashboard")
st.markdown("---")

# Sidebar - Bot Control
with st.sidebar:
    st.header("🤖 Bot Control")
    
    bot_status = is_bot_running()
    if bot_status:
        st.success("✅ Bot is Running")
        if st.button("⏹️ Stop Bot", type="primary"):
            success, message = stop_bot()
            if success:
                st.success(message)
                st.rerun()
            else:
                st.error(message)
    else:
        st.warning("⏸️ Bot is Stopped")
        if st.button("▶️ Start Bot", type="primary"):
            success, message = start_bot()
            if success:
                st.success(message)
                st.rerun()
            else:
                st.error(message)
    
    st.markdown("---")
    
    # Settings
    st.header("⚙️ Settings")
    config = load_config()
    
    with st.expander("Configure"):
        new_token = st.text_input("Telegram Bot Token", 
                                   value=config.get("telegram_bot_token", ""),
                                   type="password")
        new_chat_id = st.text_input("Telegram Chat ID", 
                                     value=config.get("telegram_chat_id", ""))
        new_interval = st.number_input("Check Interval (seconds)", 
                                       value=config.get("check_interval", 300),
                                       min_value=60,
                                       step=60)
        
        if st.button("💾 Save Settings"):
            config["telegram_bot_token"] = new_token
            config["telegram_chat_id"] = new_chat_id
            config["check_interval"] = new_interval
            save_config(config)
            st.success("Settings saved!")
    
    st.markdown("---")
    
    # Hidden keep-alive indicator (keeps session active)
    if 'keepalive_counter' not in st.session_state:
        st.session_state.keepalive_counter = 0
    st.session_state.keepalive_counter += 1
    
    # Show keep-alive status
    elapsed_keepalive = time.time() - st.session_state.last_keepalive_refresh
    if elapsed_keepalive < 120:
        st.caption(f"🟢 App awake ({int(120 - elapsed_keepalive)}s until refresh)")
    else:
        st.caption("🔄 Refreshing to stay awake...")
    
    st.caption("Made with ❤️ by Satyam Soni")

# Main Content - Tabs
tab1, tab2, tab3 = st.tabs(["📊 Products", "➕ Add Product", "📚 Help"])

# Tab 1: View Products
with tab1:
    st.header("Active Stock Alerts")
    
    # Add manual refresh button and auto-refresh indicator
    col1, col2, col3 = st.columns([2, 1, 1])
    with col1:
        st.write("")  # Spacer
    with col2:
        if st.button("🔄 Check Now", help="Trigger immediate check of all products"):
            if is_bot_running():
                trigger_immediate_check()
                st.success("✅ Check triggered! Status will update in ~10-30 seconds.")
                # Don't rerun immediately - let status update naturally
                time.sleep(0.5)  # Small delay to ensure trigger file is written
            else:
                st.warning("⚠️ Bot is not running. Start bot first!")
    with col3:
        # Auto-refresh every 30 seconds for status updates
        if 'last_auto_refresh' not in st.session_state:
            st.session_state.last_auto_refresh = time.time()
        
        elapsed = time.time() - st.session_state.last_auto_refresh
        if elapsed > 30:
            st.session_state.last_auto_refresh = time.time()
            st.rerun()
        else:
            st.caption(f"🔄 Status refresh in {int(30 - elapsed)}s")
        
        # Show keep-alive status
        elapsed_keepalive = time.time() - st.session_state.last_keepalive_refresh
        if elapsed_keepalive < 120:
            st.caption(f"🟢 Keep-alive: {int(120 - elapsed_keepalive)}s")
        else:
            st.caption("🔄 Refreshing...")
    
    products = load_products()
    
    if len(products) == 0:
        st.info("No products added yet. Add your first product in the '➕ Add Product' tab!")
    else:
        st.write(f"Monitoring **{len(products)}** product(s)")
        
        # Display products in cards
        for idx, product in enumerate(products):
            with st.container():
                col1, col2, col3 = st.columns([3, 2, 1])
                
                with col1:
                    st.subheader(f"🛒 {product['name']}")
                    st.caption(f"[Product Link]({product['url']})")
                
                with col2:
                    priority = product.get('priority', 'medium')
                    if priority == 'high':
                        st.error(f"🚨 {priority.upper()} Priority")
                    else:
                        st.info(f"ℹ️ {priority.upper()} Priority")
                    
                    status = product.get('status', 'Unknown')
                    last_checked = product.get('last_checked', 'Never')
                    
                    # Show status with color coding
                    if '✅' in status or 'In Stock' in status:
                        st.success(f"Status: {status}")
                    elif '❌' in status or 'Out of Stock' in status:
                        st.error(f"Status: {status}")
                    elif 'Checking' in status or status == 'Unknown':
                        st.warning(f"Status: {status}")
                    else:
                        st.caption(f"Status: {status}")
                    
                    if last_checked == 'Never':
                        st.caption(f"⏰ Last checked: {last_checked} - Bot needs to run first!")
                    else:
                        st.caption(f"⏰ Last checked: {last_checked}")
                    
                    # Show price info if tracking
                    if product.get('track_price', False):
                        current_price = product.get('current_price', 0)
                        target_price = product.get('target_price', 0)
                        if current_price > 0:
                            st.caption(f"💰 Current: ₹{current_price:,.0f}")
                            if target_price > 0:
                                diff = current_price - target_price
                                if diff > 0:
                                    st.caption(f"🎯 Target: ₹{target_price:,.0f} (₹{diff:,.0f} above)")
                                else:
                                    st.caption(f"🎯 Target: ₹{target_price:,.0f} ✅ Below target!")
                
                with col3:
                    if st.button("🗑️ Delete", key=f"del_{idx}"):
                        products.pop(idx)
                        save_products(products)
                        st.success("Product deleted!")
                        # Force refresh to show updated list
                        st.session_state.force_refresh = True
                        st.rerun()
                
                # Product details in expander
                with st.expander("View Details"):
                    st.write("**In-Stock Keywords:**")
                    st.write(", ".join(product['in_stock_keywords']))
                    st.write("**Out-of-Stock Keywords:**")
                    st.write(", ".join(product['out_of_stock_keywords']))
                    
                    # Price tracking details
                    if product.get('track_price', False):
                        st.markdown("---")
                        st.write("**💰 Price Tracking:**")
                        current = product.get('current_price', 0)
                        lowest = product.get('lowest_price', 0)
                        highest = product.get('highest_price', 0)
                        count = product.get('price_count', 0)
                        
                        if count > 0:
                            avg = product.get('price_sum', 0) / count
                            col1, col2, col3 = st.columns(3)
                            with col1:
                                st.metric("Current", f"₹{current:,.0f}" if current > 0 else "N/A")
                            with col2:
                                st.metric("Lowest", f"₹{lowest:,.0f}" if lowest > 0 else "N/A")
                            with col3:
                                st.metric("Highest", f"₹{highest:,.0f}" if highest > 0 else "N/A")
                            
                            st.write(f"**Average Price:** ₹{avg:,.0f}")
                            st.write(f"**Checks:** {count}")
                            
                            target = product.get('target_price', 0)
                            if target > 0:
                                st.write(f"**Target Price:** ₹{target:,.0f}")
                                if current > 0:
                                    if current <= target:
                                        st.success(f"✅ Below target by ₹{target - current:,.0f}!")
                                    else:
                                        st.warning(f"⚠️ Above target by ₹{current - target:,.0f}")
                        else:
                            st.info("No price data yet. Start bot to begin tracking!")
                
                st.markdown("---")

# Tab 2: Add Product
with tab2:
    st.header("Add New Stock Alert")
    
    with st.form("add_product_form"):
        product_name = st.text_input("Product Name*", 
                                     placeholder="e.g., iPhone 15 Pro Max")
        
        product_url = st.text_input("Product URL*", 
                                    placeholder="https://www.amazon.in/dp/...")
        
        col1, col2 = st.columns(2)
        
        with col1:
            in_stock_keywords = st.text_area("In-Stock Keywords* (one per line)", 
                                             value="add to cart\nbuy now",
                                             height=100)
        
        with col2:
            out_of_stock_keywords = st.text_area("Out-of-Stock Keywords* (one per line)", 
                                                 value="out of stock\ncurrently unavailable",
                                                 height=100)
        
        col1, col2 = st.columns(2)
        with col1:
            priority = st.selectbox("Stock Alert Priority", ["high", "medium"], index=0)
        with col2:
            track_price = st.checkbox("Track Price Changes", value=True)
        
        # Price tracking section
        if track_price:
            st.markdown("### 💰 Price Alert Settings")
            col1, col2 = st.columns(2)
            with col1:
                alert_on_price_drop = st.checkbox("Alert on Price Drop", value=False,
                                                  help="Get alerted when price drops below target")
            with col2:
                target_price = st.number_input("Target Price (₹)", min_value=0.0, value=0.0, step=100.0,
                                              help="Alert when price drops below this (0 = disabled)")
        else:
            alert_on_price_drop = False
            target_price = 0
        
        submit = st.form_submit_button("➕ Add Product", type="primary")
        
        if submit:
            if not product_name or not product_url:
                st.error("Please fill in all required fields!")
            else:
                # Create new product
                new_product = {
                    "name": product_name,
                    "url": product_url,
                    "in_stock_keywords": [k.strip() for k in in_stock_keywords.split('\n') if k.strip()],
                    "out_of_stock_keywords": [k.strip() for k in out_of_stock_keywords.split('\n') if k.strip()],
                    "priority": priority,
                    "status": "Checking...",
                    "last_checked": "Never",
                    "track_price": track_price,
                    "target_price": float(target_price) if target_price else 0,
                    "alert_on_price_drop": alert_on_price_drop,
                    "current_price": 0,
                    "lowest_price": 0,
                    "highest_price": 0,
                    "price_sum": 0,
                    "price_count": 0
                }
                
                # Add to products
                products = load_products()
                products.append(new_product)
                save_products(products)
                
                # Force immediate status update
                st.session_state.force_refresh = True
                
                # Trigger immediate check if bot is running
                if is_bot_running():
                    trigger_immediate_check()
                    st.success(f"✅ Added '{product_name}' to monitoring! Bot will check immediately...")
                    # Auto-refresh in 15 seconds to show updated status
                    time.sleep(0.1)  # Small delay to ensure save completes
                else:
                    st.success(f"✅ Added '{product_name}' to monitoring! Start bot to begin checking.")
                st.balloons()
                st.rerun()

# Tab 3: Help
with tab3:
    st.header("📚 How to Use")
    
    st.markdown("""
    ### 🚀 Quick Start
    
    1. **Add Products**: Go to '➕ Add Product' tab and add your products
    2. **Start Bot**: Click '▶️ Start Bot' in the sidebar
    3. **Get Alerts**: Receive notifications on Telegram when products are in stock!
    
    ### 📱 Setting Up Telegram
    
    1. Open Telegram and search for `@BotFather`
    2. Send `/newbot` and follow instructions
    3. Copy the bot token
    4. Search for your bot and click START
    5. Get your Chat ID from `@userinfobot`
    6. Add both to Settings
    
    ### 🔍 Finding Keywords
    
    1. Visit the product page
    2. Right-click → View Page Source
    3. Search for keywords like:
       - "add to cart"
       - "buy now"
       - "out of stock"
       - "sold out"
    4. Copy the exact text
    
    ### 🌐 Deploying Online (24/7)
    
    **Option 1: Streamlit Cloud (Current Setup)**
    - ✅ Already deployed!
    - ✅ Keep-alive mechanism prevents sleep
    - ✅ Auto-refreshes every 2 minutes
    - ⚠️ Free tier may sleep after 1 hour of NO activity
    - 💡 Keep this tab open to prevent sleep
    
    **Option 2: Render.com (Better for 24/7)**
    1. Go to render.com
    2. Create new Web Service
    3. Deploy from GitHub
    4. Add: `streamlit run dashboard.py`
    5. ✅ True 24/7 uptime (free tier)
    
    **Option 3: Railway.app**
    - Similar to Render
    - $5/month for guaranteed uptime
    
    ### 💡 Tips
    
    - Use **high priority** for must-have items
    - Add multiple keywords for better accuracy
    - Check interval: 5 minutes = good balance
    - Bot runs in background automatically
    
    ### 🆘 Troubleshooting
    
    - **Bot not starting?** → Check if `bot.py` exists
    - **No Telegram alerts?** → Verify bot token and chat ID
    - **Wrong stock status?** → Update keywords
    
    ### 📊 Features
    
    ✅ Add/Remove products via web UI  
    ✅ Real-time bot control  
    ✅ Priority-based alerts  
    ✅ Status tracking  
    ✅ Easy deployment  
    ✅ 100% FREE  
    
    ---
    
    ### 🎯 Your Current Setup
    """)
    
    config = load_config()
    col1, col2 = st.columns(2)
    
    with col1:
        st.metric("Total Products", len(load_products()))
        st.metric("Bot Status", "🟢 Running" if is_bot_running() else "🔴 Stopped")
    
    with col2:
        st.metric("Check Interval", f"{config.get('check_interval', 300) // 60} min")
        st.metric("Telegram", "✅ Configured" if config.get('telegram_bot_token') else "❌ Not Set")
