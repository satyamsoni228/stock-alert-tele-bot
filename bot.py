import requests
from bs4 import BeautifulSoup
import time
import json
import os
from datetime import datetime

PRODUCTS_FILE = "products.json"
CONFIG_FILE = "config.json"


def load_config():
    """Load configuration"""
    try:
        with open(CONFIG_FILE, 'r') as f:
            return json.load(f)
    except:
        return {
            "telegram_bot_token": "8501638991:AAFoiFtWzChrjtLpOvwH0iXYpSfRxp4IMA0",
            "telegram_chat_id": "5067314912",
            "check_interval": 300
        }


def load_products():
    """Load products from JSON file - NEVER reset to empty list"""
    try:
        with open(PRODUCTS_FILE, 'r') as f:
            products = json.load(f)
            # Ensure we always return a list, but never reset existing products
            if not isinstance(products, list):
                return []
            return products
    except FileNotFoundError:
        # File doesn't exist yet - return empty but don't create it
        return []
    except json.JSONDecodeError:
        # File exists but is corrupted - return empty to avoid crash
        print("⚠️ Warning: products.json is corrupted. Please check the file.")
        return []
    except Exception as e:
        print(f"⚠️ Error loading products: {e}")
        return []


def save_products(products):
    """Save products to JSON file"""
    with open(PRODUCTS_FILE, 'w') as f:
        json.dump(products, f, indent=2)

def merge_product_updates(current_products, updated_products):
    """Merge bot updates with current products file state (preserves dashboard changes)"""
    # Reload current state from file to get latest dashboard changes
    try:
        file_products = load_products()
    except:
        file_products = []
    
    # Create a map of current products by name+url (unique identifier)
    file_map = {}
    for p in file_products:
        key = f"{p.get('name', '')}|||{p.get('url', '')}"
        file_map[key] = p
    
    # Create a map of updated products
    updated_map = {}
    for p in updated_products:
        key = f"{p.get('name', '')}|||{p.get('url', '')}"
        updated_map[key] = p
    
    # Merge: Keep file products, but update with bot's status/price data
    merged = []
    
    # First, add all products from file (preserves dashboard adds/deletes)
    for key, file_product in file_map.items():
        if key in updated_map:
            # Product exists in both - merge bot's updates
            updated = updated_map[key]
            # Only update bot-tracked fields, preserve everything else
            # Always update status and last_checked if they exist in updated
            if 'status' in updated:
                file_product['status'] = updated['status']
            if 'last_checked' in updated:
                file_product['last_checked'] = updated['last_checked']
            
            # Merge price tracking data - always update if present in updated
            if 'current_price' in updated:
                file_product['current_price'] = updated['current_price']
            if 'lowest_price' in updated:
                file_product['lowest_price'] = updated['lowest_price']
            if 'highest_price' in updated:
                file_product['highest_price'] = updated['highest_price']
            if 'price_sum' in updated:
                file_product['price_sum'] = updated['price_sum']
            if 'price_count' in updated:
                file_product['price_count'] = updated['price_count']
        
        merged.append(file_product)
    
    # Add any new products from updated (shouldn't happen, but safety)
    for key, updated_product in updated_map.items():
        if key not in file_map:
            merged.append(updated_product)
    
    return merged


def send_telegram(message, config, urgent=False):
    """Send message to Telegram"""
    if urgent:
        message = f"🚨🚨🚨 URGENT! 🚨🚨🚨\n\n{message}"
    
    token = config.get('telegram_bot_token', '')
    chat_id = config.get('telegram_chat_id', '')
    
    if not token or not chat_id:
        print("❌ Telegram not configured!")
        return False
    
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    data = {
        "chat_id": chat_id,
        "text": message,
        "parse_mode": "HTML"
    }
    
    try:
        response = requests.post(url, data=data, timeout=10)
        if response.status_code == 200:
            print(f"✓ Message sent to Telegram!")
            return True
        else:
            print(f"✗ Failed: {response.text}")
            return False
    except Exception as e:
        print(f"✗ Error: {e}")
        return False


def extract_price(html_text, url):
    """Extract price from product page"""
    try:
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(html_text, 'html.parser')
        
        # Amazon price selectors
        price_selectors = [
            'span.a-price-whole',
            'span.a-price span.a-offscreen',
            'span.priceToPay span.a-price-whole',
            '#priceblock_ourprice',
            '#priceblock_dealprice',
            '.a-price .a-offscreen'
        ]
        
        for selector in price_selectors:
            elements = soup.select(selector)
            for element in elements:
                text = element.get_text().strip()
                # Remove currency symbols and commas
                text = text.replace('₹', '').replace(',', '').replace('.00', '').strip()
                try:
                    price = float(text)
                    if price > 0:
                        return price
                except:
                    continue
        
        return 0
    except Exception as e:
        print(f"  Price extraction error: {e}")
        return 0


def check_stock(product):
    """Check if product is in stock and get price"""
    try:
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8',
            'Accept-Language': 'en-US,en;q=0.5',
            'Accept-Encoding': 'gzip, deflate, br',
            'Connection': 'keep-alive',
            'Upgrade-Insecure-Requests': '1'
        }
        
        print(f"  Checking: {product['name']}...")
        print(f"  URL: {product['url']}")
        response = requests.get(product['url'], headers=headers, timeout=20)
        
        if response.status_code != 200:
            print(f"  ⚠️  Error: HTTP {response.status_code}")
            return None, 0
        
        page_text = response.text
        page_text_lower = page_text.lower()
        page_length = len(page_text)
        
        print(f"  Page loaded: {page_length} characters")
        
        # Check if page is JavaScript-rendered (very small HTML, likely SPA)
        is_js_rendered = page_length < 10000 and ('<div id="body">' in page_text or 'vue' in page_text_lower or 'react' in page_text_lower or 'angular' in page_text_lower)
        
        if is_js_rendered:
            print(f"  ⚠️  JavaScript-rendered page detected (SPA)")
            print(f"  ⚠️  Cannot check stock without browser automation")
            print(f"  💡 Suggestion: Use Selenium/Playwright or check API endpoints")
            # For JS sites, we can't determine status from HTML alone
            # Return None (unknown) but don't fail completely
            return None, 0
        
        # Extract price if tracking enabled
        price = 0
        if product.get('track_price', False):
            price = extract_price(page_text, product['url'])
            if price > 0:
                print(f"  💰 Price: ₹{price:,.0f}")
        
        # Check if OUT of stock
        for keyword in product['out_of_stock_keywords']:
            if keyword.lower() in page_text_lower:
                print(f"  ❌ Out of stock (found: '{keyword}')")
                return False, price
        
        # Check if IN stock
        for keyword in product['in_stock_keywords']:
            if keyword.lower() in page_text_lower:
                print(f"  ✅ IN STOCK! (found: '{keyword}')")
                return True, price
        
        print(f"  ❓ Status unclear - no keywords found")
        print(f"  💡 Page might be JavaScript-rendered or keywords need updating")
        return None, price
        
    except Exception as e:
        print(f"  ✗ Error: {e}")
        import traceback
        traceback.print_exc()
        return None, 0


def main():
    """Main monitoring loop"""
    import sys
    
    # Check for stop flag (from Streamlit session state if available)
    stop_flag = None
    try:
        import streamlit as st
        if hasattr(st.session_state, 'bot_stop_flag'):
            stop_flag = st.session_state.bot_stop_flag
    except:
        pass
    
    print("\n" + "="*60)
    print("🚀 STOCK ALERT BOT STARTED!")
    print("="*60)
    
    config = load_config()
    print(f"📱 Telegram: {config.get('telegram_chat_id', 'Not configured')}")
    print(f"⏰ Check interval: {config.get('check_interval', 300) // 60} minutes")
    print("="*60 + "\n")
    
    # Send startup message
    products = load_products()
    startup_msg = "✅ Stock Alert Bot Started!\n\n"
    startup_msg += f"Monitoring {len(products)} product(s)\n"
    startup_msg += f"Checking every {config.get('check_interval', 300) // 60} minutes\n\n"
    startup_msg += "You'll get alerts when products are back in stock! 🎉"
    send_telegram(startup_msg, config)
    
    # Track status to detect changes
    previous_status = {}
    check_count = 0
    first_check = True  # Flag to do immediate first check
    
    while True:
        # Check stop flag
        if stop_flag and stop_flag.is_set():
            print("\n\n👋 Stopping bot (stop flag set)...")
            send_telegram("🛑 Stock Alert Bot Stopped", config)
            break
        
        try:
            # Check for immediate check trigger OR first check
            trigger_file = "trigger_check.flag"
            should_check_now = False
            if os.path.exists(trigger_file):
                try:
                    os.remove(trigger_file)
                    should_check_now = True
                    print("🔔 Immediate check triggered!")
                except:
                    pass
            
            # On first check, ALWAYS check immediately (don't wait for interval)
            if first_check:
                should_check_now = True
                print("🚀 FIRST CHECK - Checking immediately!")
            
            # Reload config and products each loop (in case changed via dashboard)
            config = load_config()
            products = load_products()
            
            if len(products) == 0:
                print("No products to monitor. Waiting...")
                time.sleep(60)
                continue
            
            # CRITICAL: Only update products that exist, never reset the list
            # This ensures manually added products are never lost
            
            check_count += 1
            now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            
            print(f"\n{'='*60}")
            print(f"Check #{check_count} at {now}")
            print(f"Monitoring {len(products)} product(s)")
            print(f"{'='*60}")
            
            # Create a working copy to track updates
            products_to_check = products.copy()
            updated_products = []
            
            for idx, product in enumerate(products_to_check):
                name = product['name']
                url = product.get('url', '')
                
                # Skip if product was deleted (check current file state)
                try:
                    current_products = load_products()
                    current_names_urls = {(p.get('name', ''), p.get('url', '')) for p in current_products}
                    if (name, url) not in current_names_urls:
                        print(f"  ⏭️  Skipping {name} - was deleted from dashboard")
                        continue
                except:
                    pass
                
                status, price = check_stock(product)
                
                # Create updated product copy
                updated_product = product.copy()
                
                # Update product status
                if status is True:
                    updated_product['status'] = "✅ In Stock"
                elif status is False:
                    updated_product['status'] = "❌ Out of Stock"
                else:
                    updated_product['status'] = "❓ Unknown"
                
                updated_product['last_checked'] = now
                
                # Update price tracking
                if updated_product.get('track_price', False) and price > 0:
                    updated_product['current_price'] = price
                    
                    # Initialize price tracking
                    if updated_product.get('lowest_price', 0) == 0:
                        updated_product['lowest_price'] = price
                        updated_product['highest_price'] = price
                        updated_product['price_sum'] = price
                        updated_product['price_count'] = 1
                    else:
                        # Update stats
                        if price < updated_product.get('lowest_price', 0):
                            updated_product['lowest_price'] = price
                        if price > updated_product.get('highest_price', 0):
                            updated_product['highest_price'] = price
                        updated_product['price_sum'] = updated_product.get('price_sum', 0) + price
                        updated_product['price_count'] = updated_product.get('price_count', 0) + 1
                
                updated_products.append(updated_product)
                
                # Check if changed from OUT to IN stock
                prev = previous_status.get(name)
                
                # Stock alert
                if status == True and (prev == False or prev is None):
                    # 🎉 BACK IN STOCK!
                    is_urgent = updated_product.get('priority') == 'high'
                    
                    alert = f"🎉 <b>{name}</b> is BACK IN STOCK!\n\n"
                    alert += f"🔗 Link: {updated_product['url']}\n\n"
                    
                    if price > 0:
                        alert += f"💰 Price: ₹{price:,.0f}\n"
                        target = updated_product.get('target_price', 0)
                        if target > 0:
                            if price <= target:
                                alert += f"🎯 Below target price! (Target: ₹{target:,.0f})\n"
                            else:
                                alert += f"⚠️ Above target by ₹{price - target:,.0f} (Target: ₹{target:,.0f})\n"
                    
                    alert += f"\n⏰ Time: {now}\n"
                    
                    if is_urgent:
                        alert += "\n🔥 HIGH PRIORITY - BUY NOW!"
                    
                    send_telegram(alert, config, urgent=is_urgent)
                    print(f"  🔔 STOCK ALERT SENT!")
                
                # Price drop alert
                if updated_product.get('alert_on_price_drop', False) and price > 0:
                    target = updated_product.get('target_price', 0)
                    prev_price = previous_status.get(f"{name}_price", 0)
                    
                    if target > 0 and price <= target and prev_price > target:
                        # Price dropped below target!
                        alert = f"💰 <b>PRICE DROP ALERT!</b>\n\n"
                        alert += f"<b>{name}</b>\n\n"
                        alert += f"Current Price: ₹{price:,.0f}\n"
                        alert += f"Target Price: ₹{target:,.0f}\n"
                        alert += f"You save: ₹{target - price:,.0f}! 🎉\n\n"
                        alert += f"🔗 Link: {updated_product['url']}\n\n"
                        alert += f"⏰ Time: {now}\n"
                        
                        send_telegram(alert, config, urgent=True)
                        print(f"  🔔 PRICE ALERT SENT!")
                
                previous_status[name] = status
                previous_status[f"{name}_price"] = price
                time.sleep(2)  # Delay between products
            
            # Save updated products with status
            # Reload current file state first to preserve any dashboard changes
            try:
                current_file_products = load_products()
                # Create a map of current products
                current_map = {}
                for p in current_file_products:
                    key = f"{p.get('name', '')}|||{p.get('url', '')}"
                    current_map[key] = p
                
                # Update current products with bot's status updates
                for updated in updated_products:
                    key = f"{updated.get('name', '')}|||{updated.get('url', '')}"
                    if key in current_map:
                        # Update status and last_checked
                        current_map[key]['status'] = updated.get('status', current_map[key].get('status', 'Unknown'))
                        current_map[key]['last_checked'] = updated.get('last_checked', current_map[key].get('last_checked', 'Never'))
                        # Update price tracking
                        if 'current_price' in updated:
                            current_map[key]['current_price'] = updated['current_price']
                        if 'lowest_price' in updated:
                            current_map[key]['lowest_price'] = updated['lowest_price']
                        if 'highest_price' in updated:
                            current_map[key]['highest_price'] = updated['highest_price']
                        if 'price_sum' in updated:
                            current_map[key]['price_sum'] = updated['price_sum']
                        if 'price_count' in updated:
                            current_map[key]['price_count'] = updated['price_count']
                
                # Save the merged products
                final_products = list(current_map.values())
                save_products(final_products)
                print(f"✅ Saved {len(final_products)} product(s) with updated status")
            except Exception as e:
                print(f"❌ Error saving products: {e}")
                # Fallback: just save updated products
                try:
                    save_products(updated_products)
                    print(f"⚠️ Saved {len(updated_products)} product(s) (fallback mode)")
                except Exception as e2:
                    print(f"❌ CRITICAL: Could not save products: {e2}")
            
            # Mark first check as done
            if first_check:
                first_check = False
                print(f"\n✅ First check completed! Status updated.")
            
            # If immediate check was triggered, check again in 10 seconds
            if should_check_now:
                print(f"\n⏰ Immediate check completed. Next check in 10 seconds...")
                time.sleep(10)
            else:
                check_interval = config.get('check_interval', 300)
                print(f"\n😴 Sleeping {check_interval // 60} minutes...")
                time.sleep(check_interval)
            
        except KeyboardInterrupt:
            print("\n\n👋 Stopping bot...")
            send_telegram("🛑 Stock Alert Bot Stopped", config)
            break
            
        except Exception as e:
            print(f"\n❌ Error: {e}")
            time.sleep(60)


if __name__ == "__main__":
    main()
