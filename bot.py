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
    """Load products from JSON file"""
    try:
        with open(PRODUCTS_FILE, 'r') as f:
            return json.load(f)
    except:
        return []


def save_products(products):
    """Save products to JSON file"""
    with open(PRODUCTS_FILE, 'w') as f:
        json.dump(products, f, indent=2)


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
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36'
        }
        
        print(f"  Checking: {product['name']}...")
        response = requests.get(product['url'], headers=headers, timeout=15)
        
        if response.status_code != 200:
            print(f"  ⚠️  Error: HTTP {response.status_code}")
            return None, 0
        
        page_text = response.text
        page_text_lower = page_text.lower()
        
        # Extract price if tracking enabled
        price = 0
        if product.get('track_price', False):
            price = extract_price(page_text, product['url'])
            if price > 0:
                print(f"  💰 Price: ₹{price:,.0f}")
        
        # Check if OUT of stock
        for keyword in product['out_of_stock_keywords']:
            if keyword.lower() in page_text_lower:
                print(f"  ❌ Out of stock")
                return False, price
        
        # Check if IN stock
        for keyword in product['in_stock_keywords']:
            if keyword.lower() in page_text_lower:
                print(f"  ✅ IN STOCK!")
                return True, price
        
        print(f"  ❓ Status unclear")
        return None, price
        
    except Exception as e:
        print(f"  ✗ Error: {e}")
        return None, 0


def main():
    """Main monitoring loop"""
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
    
    while True:
        try:
            # Reload config and products each loop (in case changed via dashboard)
            config = load_config()
            products = load_products()
            
            if len(products) == 0:
                print("No products to monitor. Waiting...")
                time.sleep(60)
                continue
            
            check_count += 1
            now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            
            print(f"\n{'='*60}")
            print(f"Check #{check_count} at {now}")
            print(f"Monitoring {len(products)} product(s)")
            print(f"{'='*60}")
            
            for idx, product in enumerate(products):
                name = product['name']
                status, price = check_stock(product)
                
                # Update product status
                if status is True:
                    products[idx]['status'] = "✅ In Stock"
                elif status is False:
                    products[idx]['status'] = "❌ Out of Stock"
                else:
                    products[idx]['status'] = "❓ Unknown"
                
                products[idx]['last_checked'] = now
                
                # Update price tracking
                if product.get('track_price', False) and price > 0:
                    products[idx]['current_price'] = price
                    
                    # Initialize price tracking
                    if products[idx].get('lowest_price', 0) == 0:
                        products[idx]['lowest_price'] = price
                        products[idx]['highest_price'] = price
                        products[idx]['price_sum'] = price
                        products[idx]['price_count'] = 1
                    else:
                        # Update stats
                        if price < products[idx]['lowest_price']:
                            products[idx]['lowest_price'] = price
                        if price > products[idx]['highest_price']:
                            products[idx]['highest_price'] = price
                        products[idx]['price_sum'] = products[idx].get('price_sum', 0) + price
                        products[idx]['price_count'] = products[idx].get('price_count', 0) + 1
                
                # Check if changed from OUT to IN stock
                prev = previous_status.get(name)
                
                # Stock alert
                if status == True and (prev == False or prev is None):
                    # 🎉 BACK IN STOCK!
                    is_urgent = product.get('priority') == 'high'
                    
                    alert = f"🎉 <b>{name}</b> is BACK IN STOCK!\n\n"
                    alert += f"🔗 Link: {product['url']}\n\n"
                    
                    if price > 0:
                        alert += f"💰 Price: ₹{price:,.0f}\n"
                        target = product.get('target_price', 0)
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
                if product.get('alert_on_price_drop', False) and price > 0:
                    target = product.get('target_price', 0)
                    prev_price = previous_status.get(f"{name}_price", 0)
                    
                    if target > 0 and price <= target and prev_price > target:
                        # Price dropped below target!
                        alert = f"💰 <b>PRICE DROP ALERT!</b>\n\n"
                        alert += f"<b>{name}</b>\n\n"
                        alert += f"Current Price: ₹{price:,.0f}\n"
                        alert += f"Target Price: ₹{target:,.0f}\n"
                        alert += f"You save: ₹{target - price:,.0f}! 🎉\n\n"
                        alert += f"🔗 Link: {product['url']}\n\n"
                        alert += f"⏰ Time: {now}\n"
                        
                        send_telegram(alert, config, urgent=True)
                        print(f"  🔔 PRICE ALERT SENT!")
                
                previous_status[name] = status
                previous_status[f"{name}_price"] = price
                time.sleep(2)  # Delay between products
            
            # Save updated products with status
            save_products(products)
            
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
