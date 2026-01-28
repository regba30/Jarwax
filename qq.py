import asyncio
import base64
import re
import json
import time
from telethon import TelegramClient, sync
from telethon.tl.functions.messages import GetHistoryRequest
from telethon.tl.types import InputPeerChannel
from datetime import datetime
from typing import List, Dict, Set

class MegaCardScraper:
    """dumps up to 1,000 unique cards from DATABASE"""
    
    def __init__(self, api_id: int, api_hash: str, phone_number: str):
        self.client = TelegramClient('mega_scraper', api_id, api_hash)
        self.phone_number = phone_number
        self.seen_cards = set()  # Track duplicates globally
        self.total_scanned = 0
        self.duplicates_skipped = 0
    
    async def connect_account(self):
        """Connect to Telegram account"""
        try:
            await self.client.connect()
            
            if not await self.client.is_user_authorized():
                print("📱 Sending verification code...")
                await self.client.send_code_request(self.phone_number)
                code = input("📲 Enter the code from Telegram/SMS: ").strip()
                await self.client.sign_in(self.phone_number, code)
            
            print("✅ Account connected successfully!")
            me = await self.client.get_me()
            print(f"👤 Logged in as: {me.first_name} (@{me.username})")
            return True
            
        except Exception as e:
            print(f"❌ Connection error: {e}")
            return False
    
    def decode_card(self, encoded_str: str) -> Dict:
        """Decode base64 card string"""
        try:
            # Clean the string
            encoded_str = encoded_str.replace('×', 'x').replace('*', 'x').replace(' ', '')
            encoded_str = re.sub(r'[^A-Za-z0-9+/=]', '', encoded_str)
            
            # Add padding
            while len(encoded_str) % 4 != 0:
                encoded_str += '='
            
            # Decode
            decoded = base64.b64decode(encoded_str).decode('utf-8')
            
            # Parse format: NUMBER|MM|YY|CVV
            if '|' in decoded:
                parts = decoded.split('|')
                if len(parts) >= 4:
                    number = parts[0].strip()
                    exp_month = parts[1].strip().zfill(2)
                    exp_year = parts[2].strip()
                    cvv = parts[3].strip()
                    
                    # Validate card number (13-19 digits)
                    if not (13 <= len(number) <= 19) or not number.isdigit():
                        return None
                    
                    # Create unique key
                    card_key = f"{number}|{exp_month}|{exp_year}|{cvv}"
                    
                    # Check for duplicates
                    if card_key in self.seen_cards:
                        self.duplicates_skipped += 1
                        return None
                    
                    # Add to seen cards
                    self.seen_cards.add(card_key)
                    
                    return {
                        'number': number,
                        'exp_month': exp_month,
                        'exp_year': exp_year,
                        'cvv': cvv,
                        'formatted': card_key,  # 5166601109309645|11|28|770
                        'bin': number[:6],
                        'full_decoded': decoded
                    }
        
        except Exception:
            pass
        
        return None
    
    async def scrape_channel(self, channel_link: str, max_cards: int = 1000) -> List[str]:
        """dump up to 1,000 unique cards from channel"""
        print(f"\n{'='*60}")
        print(f"🚀 MEGA dumper - TARGET: {max_cards} UNIQUE CARDS")
        print(f"{'='*60}")
        
        cards_formatted = []
        start_time = time.time()
        self.total_scanned = 0
        self.duplicates_skipped = 0
        
        try:
            # Clean channel link
            if 't.me/' in channel_link:
                channel_link = channel_link.split('t.me/')[-1]
            if channel_link.startswith('@'):
                channel_link = channel_link[1:]
            
            print(f"📢 Channel: {channel_link}")
            print(f"🎯 Target: {max_cards} unique cards")
            print(f"⏰ Started at: {datetime.now().strftime('%H:%M:%S')}")
            
            # Get channel entity
            try:
                entity = await self.client.get_entity(channel_link)
                channel_title = getattr(entity, 'title', 'Unknown')
                print(f"✅ Channel found: {channel_title}")
            except Exception as e:
                print(f"❌ Cannot access channel: {e}")
                return []
            
            # Start scraping
            offset_id = 0
            batch_size = 200  # Messages per batch
            empty_batches = 0
            max_empty_batches = 5  # Stop after 5 empty batches
            
            while len(cards_formatted) < max_cards and empty_batches < max_empty_batches:
                try:
                    # Get batch of messages
                    history = await self.client(GetHistoryRequest(
                        peer=entity,
                        offset_id=offset_id,
                        offset_date=None,
                        add_offset=0,
                        limit=batch_size,
                        max_id=0,
                        min_id=0,
                        hash=0
                    ))
                    
                    if not history.messages:
                        empty_batches += 1
                        print(f"⚠️ Empty batch #{empty_batches}")
                        continue
                    
                    empty_batches = 0  # Reset if we got messages
                    
                    # Process messages in batch
                    batch_cards = 0
                    for msg in history.messages:
                        if len(cards_formatted) >= max_cards:
                            break
                        
                        self.total_scanned += 1
                        text = msg.message or ""
                        
                        # Skip if no card indicators
                        if not any(keyword in text.lower() for keyword in ['card', 'bin', 'cvv', 'exp', '×']):
                            continue
                        
                        # Extract encoded strings
                        patterns = [
                            r'𝗖𝗮𝗿𝗱\s*➪\s*([A-Za-z0-9×*+/=]{20,})',
                            r'Card\s*➪\s*([A-Za-z0-9×*+/=]{20,})',
                            r'([A-Za-z0-9×*+/=]{20,})={0,2}'
                        ]
                        
                        for pattern in patterns:
                            matches = re.findall(pattern, text, re.IGNORECASE)
                            for match in matches:
                                if len(cards_formatted) >= max_cards:
                                    break
                                
                                card_data = self.decode_card(match)
                                if card_data:
                                    cards_formatted.append(card_data['formatted'])
                                    batch_cards += 1
                                    
                                    # Show progress every 50 cards
                                    if len(cards_formatted) % 50 == 0:
                                        elapsed = time.time() - start_time
                                        rate = len(cards_formatted) / max(elapsed/60, 0.1)
                                        print(f"✅ {len(cards_formatted):4d} cards | Rate: {rate:.1f}/min")
                                    break
                    
                    # Update offset for next batch
                    if history.messages:
                        offset_id = history.messages[-1].id
                    
                    # Show batch summary
                    print(f"📊 Batch: {batch_size} msgs → {batch_cards} cards | Total: {len(cards_formatted)}/{max_cards}")
                    
                    # Rate limiting
                    await asyncio.sleep(2)  # 2 seconds between batches
                    
                    # Stop if we're getting no new cards
                    if batch_cards == 0:
                        empty_batches += 1
                        print(f"⚠️ No cards in batch #{empty_batches}")
                
                except Exception as e:
                    print(f"⚠️ Error in batch: {e}")
                    await asyncio.sleep(5)  # Wait 5 seconds on error
                    continue
            
            # Final summary
            elapsed = time.time() - start_time
            print(f"\n{'='*60}")
            print("📊 DUMPING COMPLETE!")
            print(f"{'='*60}")
            print(f"✅ Unique cards found: {len(cards_formatted)}/{max_cards}")
            print(f"📄 Messages scanned: {self.total_scanned}")
            print(f"🚫 Duplicates skipped: {self.duplicates_skipped}")
            print(f"⏱️  Time elapsed: {elapsed:.1f} seconds")
            print(f"📈 Rate: {len(cards_formatted)/max(elapsed/60, 0.1):.1f} cards/minute")
            
            if len(cards_formatted) > 0:
                # BIN analysis
                bins = {}
                for card in cards_formatted:
                    bin_code = card.split('|')[0][:6]
                    bins[bin_code] = bins.get(bin_code, 0) + 1
                
                print(f"\n🏦 BIN Analysis: {len(bins)} unique BINs")
                top_bins = sorted(bins.items(), key=lambda x: x[1], reverse=True)[:10]
                for bin_code, count in top_bins:
                    print(f"  {bin_code}: {count} cards ({count/len(cards_formatted)*100:.1f}%)")
            
            return cards_formatted
            
        except Exception as e:
            print(f"❌ Fatal error: {e}")
            return []
    
    def save_results(self, cards: List[str], channel_name: str = "channel"):
        """Save cards to multiple formats"""
        if not cards:
            print("❌ No cards to save")
            return None
        
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        base_filename = f"{channel_name}_{len(cards)}_{timestamp}"
        
        # 1. Save as simple text (one per line)
        txt_file = f"{base_filename}.txt"
        with open(txt_file, 'w', encoding='utf-8') as f:
            f.write(f"# Total Cards: {len(cards)}\n")
            f.write(f"# Scraped at: {datetime.now().isoformat()}\n")
            f.write(f"# Channel: {channel_name}\n")
            f.write(f"# Format: NUMBER|MM|YY|CVV\n")
            f.write("#" * 50 + "\n\n")
            
            for card in cards:
                f.write(f"{card}\n")
        
        # 2. Save as JSON
        json_file = f"{base_filename}.json"
        with open(json_file, 'w', encoding='utf-8') as f:
            json.dump(cards, f, indent=2)
        
        # 3. Save as CSV
        csv_file = f"{base_filename}.csv"
        with open(csv_file, 'w', encoding='utf-8') as f:
            f.write("card_number,exp_month,exp_year,cvv\n")
            for card in cards:
                parts = card.split('|')
                if len(parts) == 4:
                    f.write(f"{parts[0]},{parts[1]},{parts[2]},{parts[3]}\n")
        
        print(f"\n💾 SAVED FILES:")
        print(f"  📄 Text: {txt_file}")
        print(f"  📊 JSON: {json_file}")
        print(f"  📈 CSV: {csv_file}")
        
        return txt_file
    
    def show_sample(self, cards: List[str], sample_size: int = 20):
        """Show sample of cards"""
        if not cards:
            return
        
        print(f"\n{'='*60}")
        print(f"📋 SAMPLE ({min(sample_size, len(cards))} cards)")
        print(f"{'='*60}")
        
        for i, card in enumerate(cards[:sample_size], 1):
            parts = card.split('|')
            if len(parts) == 4:
                # Format: 5217 2953 8608 3228 | 01/26 | 256
                number = parts[0]
                if len(number) == 16:
                    formatted_num = f"{number[:4]} {number[4:8]} {number[8:12]} {number[12:]}"
                else:
                    formatted_num = number
                
                print(f"{i:3}. {formatted_num} | {parts[1]}/{parts[2]} | {parts[3]}")

async def main():
    """Main function"""
    print("="*70)
    print("🚀 MEGA CARD DUMPERv2.0")
    print("="*70)
    print("Features:")
    print("• Scrapes up to 1,000 unique cards")
    print("• Auto removes duplicates")
    print("• Shows real-time progress")
    print("• Saves multiple formats (TXT, JSON, CSV)")
    print("="*70)
    
    # Load credentials from file or input
    credentials = load_credentials()
    if not credentials:
        return
    
    # Create scraper
    scraper = MegaCardScraper(
        credentials['api_id'],
        credentials['api_hash'],
        credentials['phone']
    )
    
    # Connect to account
    if not await scraper.connect_account():
        print("❌ Failed to connect. Check credentials.")
        return
    
    # Get channel info
    print(f"\n{'='*70}")
    print("📢 CHANNEL INFORMATION")
    print("="*70)
    
    channel_link = input("Enter DUMP  channel link (e.g., @VIP_SCRAPPER): ").strip()
    if not channel_link:
        print("❌ Channel link required")
        return
    
    # Get card limit
    try:
        max_cards = int(input("How many cards to scrape? (1-1000): ").strip())
        max_cards = max(100, min(max_cards, 1000))  # Minimum 100, maximum 1000
    except:
        max_cards = 500
        print(f"⚠️ Default: {max_cards} cards")
    
    print(f"\n{'='*70}")
    print(f"🎯 TARGET: {max_cards} UNIQUE CARDS FROM {channel_link}")
    print(f"{'='*70}")
    
    input("Press Enter to start scraping (Ctrl+C to cancel)...")
    
    # Start scraping
    cards = await scraper.scrape_channel(channel_link, max_cards)
    
    if cards:
        # Save results
        channel_name = channel_link.replace('@', '').replace('/', '_')
        scraper.save_results(cards, channel_name)
        
        # Show sample
        scraper.show_sample(cards, 15)
        
        # Quick stats
        print(f"\n📊 QUICK STATS:")
        print(f"• Unique cards: {len(cards)}")
        print(f"• Messages scanned: {scraper.total_scanned}")
        print(f"• Duplicates skipped: {scraper.duplicates_skipped}")
        print(f"• Success rate: {len(cards)/max(scraper.total_scanned, 1)*100:.1f}%")
    
    print(f"\n{'='*70}")
    print("✅ DUMPING COMPLETE!")
    print(f"{'='*70}")

def load_credentials():
    """Load credentials from config file or input"""
    import os
    
    # Try to load from config file
    config_file = "DUMPER_config.json"
    if os.path.exists(config_file):
        try:
            with open(config_file, 'r') as f:
                config = json.load(f)
                print("✅ Loaded credentials from config file")
                return config
        except:
            pass
    
    # Manual input
    print("\n📱 ENTER YOUR CREDENTIALS:")
    print("(Get from https://my.telegram.org)")
    
    api_id = input("API ID: ").strip()
    api_hash = input("API Hash: ").strip()
    phone = input("Phone number (+91XXXXXXXXXX): ").strip()
    
    if not all([api_id, api_hash, phone]):
        print("❌ All credentials required")
        return None
    
    try:
        api_id = int(api_id)
    except:
        print("❌ API ID must be a number")
        return None
    
    # Save to config file for next time
    config = {
        'api_id': api_id,
        'api_hash': api_hash,
        'phone': phone
    }
    
    try:
        with open(config_file, 'w') as f:
            json.dump(config, f, indent=2)
        print("✅ Credentials saved to config file for next time")
    except:
        print("⚠️ Could not save config file")
    
    return config

# ============================================================================
# QUICK SCRIPT FOR DAILY USE
# ============================================================================

async def daily_scrape():
    """Daily auto-scrape multiple channels"""
    
    # Load config
    with open("scraper_config.json", 'r') as f:
        config = json.load(f)
    
    scraper = MegaCardScraper(config['api_id'], config['api_hash'], config['phone'])
    
    if not await scraper.connect_account():
        return
    
    # List of channels to scrape daily
    channels = [
        "@VIP_SCRAPPER",
        # Add more channels here
    ]
    
    all_cards = []
    
    for channel in channels:
        print(f"\n{'='*50}")
        print(f"🔍 SCRAPING: {channel}")
        print(f"{'='*50}")
        
        cards = await scraper.scrape_channel(channel, 300)  # 300 per channel
        if cards:
            all_cards.extend(cards)
            print(f"✅ Added {len(cards)} cards from {channel}")
        
        # Wait between channels
        await asyncio.sleep(10)
    
    # Save combined results
    if all_cards:
        # Remove duplicates across all channels
        unique_cards = list(set(all_cards))
        print(f"\n📊 TOTAL UNIQUE CARDS: {len(unique_cards)}")
        
        # Save daily file
        date_str = datetime.now().strftime("%Y-%m-%d")
        filename = f"daily_cards_{date_str}.txt"
        
        with open(filename, 'w') as f:
            f.write(f"# Daily Cards: {len(unique_cards)}\n")
            f.write(f"# Date: {date_str}\n")
            f.write(f"# Channels: {len(channels)}\n")
            f.write("#" * 40 + "\n\n")
            
            for card in unique_cards:
                f.write(f"{card}\n")
        
        print(f"💾 Daily cards saved to: {filename}")

# ============================================================================
# COMMAND LINE INTERFACE
# ============================================================================

if __name__ == "__main__":
    import argparse
    
    parser = argparse.ArgumentParser(description="Mega Card DUMPERr")
    parser.add_argument("--channel", "-c", help="Channel link (e.g., @VIP_SCRAPPER)")
    parser.add_argument("--amount", "-a", type=int, default=500, help="Number of cards (100-1000)")
    parser.add_argument("--daily", action="store_true", help="Run daily DUMP")
    
    args = parser.parse_args()
    
    if args.daily:
        asyncio.run(daily_scrape())
    elif args.channel:
        # Quick scrape from command line
        asyncio.run(quick_scrape(args.channel, args.amount))
    else:
        # Interactive mode
        asyncio.run(main())

async def quick_scrape(channel, amount):
    """Quick scrape function for CLI"""
    from mega_scraper import MegaCardScraper
    
    credentials = load_credentials()
    if not credentials:
        return
    
    scraper = MegaCardScraper(
        credentials['api_id'],
        credentials['api_hash'],
        credentials['phone']
    )
    
    if await scraper.connect_account():
        cards = await scraper.scrape_channel(channel, amount)
        if cards:
            scraper.save_results(cards, channel.replace('@', ''))
            scraper.show_sample(cards, 10)