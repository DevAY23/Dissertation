

from camoufox.sync_api import Camoufox
from bs4 import BeautifulSoup
import pandas as pd
from datetime import datetime, timedelta
import time, random, os
import pyttsx3, gc




BASE = "https://www.thehindubusinessline.com"
PROFILE_DIR = "hbl-profile"


# ============================================================================
# NIFTY 50 RELEVANCE FILTER
# ============================================================================

NIFTY_KEYWORDS = {
    # Market indices
    'nifty', 'sensex', 'bse', 'nse', 'stock market', 'equity', 'indices',
    'benchmark', 'index', 'market rally', 'market crash', 'market fall',

    # Financial/Economic
    'gdp', 'inflation', 'fiscal', 'monetary policy', 'interest rate',
    'repo rate', 'rbi', 'reserve bank', 'economic growth', 'recession',
    'budget', 'deficit', 'forex', 'rupee', 'dollar', 'fii', 'dii',

    # Corporate/Business (high impact)
    'quarterly results', 'earnings', 'profit', 'revenue', 'q1', 'q2', 'q3', 'q4',
    'ipo', 'buyback', 'dividend', 'merger', 'acquisition', 'disinvestment',

    # Nifty 50 major sectors
    'banking', 'it sector', 'pharma', 'auto sector', 'metal', 'oil',
    'energy', 'fmcg', 'infrastructure', 'cement', 'steel',

    # Major Nifty 50 stocks
    'reliance', 'tcs', 'hdfc', 'icici', 'infosys', 'bharti airtel',
    'itc', 'sbi', 'axis bank', 'kotak', 'wipro', 'hcl tech',
    'maruti', 'bajaj', 'asian paints', 'titan', 'ultratech',
    'larsen toubro', 'l&t', 'sun pharma', 'dr reddy',

    # Policy/Regulatory
    'sebi', 'corporate tax', 'gst impact', 'policy', 'reform',
    'foreign investment'
}

EXCLUDED_CATEGORIES = {
    "video",
    "videos",
    "podcast",
    "photo",
    "photos",
    "gallery"
}

def is_nifty_relevant(row):
    if (row.get("category") or "").strip().lower() in EXCLUDED_CATEGORIES:
        return False

    text = f"{row['headline']} {row.get('category','')}".lower()
    return any(k in text for k in NIFTY_KEYWORDS)



def archive_url(date, page=1):
    y, m, d = date.strftime("%Y"), date.strftime("%m"), date.strftime("%d")
    if page == 1:
        return f"{BASE}/archive/web/{y}/{m}/{d}/"
    return f"{BASE}/archive/web/{y}/{m}/{d}/?page={page}"


def wait_for_content(page, timeout=45):
    start = time.time()
    last_count = 0
    stable_ticks = 0

    while time.time() - start < timeout:
        try:
            # Must still be on archive page
            if "/archive/web/" not in page.url:
                time.sleep(1)
                continue

            items = page.query_selector_all("div.element")
            count = len(items)

            if count >= 1:
                if count == last_count:
                    stable_ticks += 1
                else:
                    stable_ticks = 0

                if stable_ticks >= 3:
                    return True  # content is stable

                last_count = count

            time.sleep(1)

        except:
            time.sleep(1)

    return False


def scrape_page(page, date, page_no):
    """Extract articles from current page"""
    
    soup = BeautifulSoup(page.content(), "html.parser")
    items = soup.find_all("div", class_="element")

    data = []
    for it in items:
        title_div = it.find("div", class_="title")
        if not title_div:
            continue

        a = title_div.find("a")
        if not a:
            continue

        url = a.get("href")
        if url and not url.startswith("http"):
            url = BASE + url

        label = it.find("h4", class_="label")
        category = label.get_text(strip=True) if label else None

        data.append({
            "date": date.strftime("%Y-%m-%d"),
            "headline": a.get_text(strip=True),
            "category": category,
            "url": url,
            "page": page_no
        })

    # Check for next page
    has_next = bool(soup.select_one("ul.pagination li.page-item.next"))
    
    return data, has_next


def scrape_date(page, date, max_pages=8):
    """Scrape all pages for a date"""
    all_rows = []
    try:
        for p in range(1, max_pages + 1):
            url = archive_url(date, p)
            print(f"    Page {p} -> ", end="", flush=True)

            try:
                # Navigate
                #time.sleep(random.uniform(0.8, 2.2))
                page.goto(url, wait_until="domcontentloaded", timeout=60000)
            
                # Wait for actual content (not Cloudflare)
                content_loaded = wait_for_content(page, timeout=30)
            
                if not content_loaded:
                    action = cloudflare_wait_loop(page, date, url)
                    if action in ("blank", "error"):
                        break 
            
                # Parse articles
                rows, has_next = scrape_page(page, date, p)

                if not rows:
                    print("no articles")
                    break
                if not has_next:
                    print("last page reached")
                    break


                all_rows.extend(rows)
                print(f"✓ {len(rows)} articles")

                if len(rows) < 50:
                    break

                #time.sleep(random.uniform(2.5, 4.0))  # Delay between pages
            
            except Exception as e:
                print(f"Error: {str(e)[:50]}")
                break
    except Exception as e:
        print(f"Error: {str(e)[:50]}")
  

    return all_rows



def speak(msg):
    try:
        _tts = pyttsx3.init()
        _tts.setProperty("volume", 1.0)   # full volume
        _tts.setProperty("rate", 155)     # human-like
        _tts.stop()              # 🔑 reset engine state
        _tts.say(msg)
        _tts.runAndWait()
    except:
        pass

SKIPPED_LOG = []

def cloudflare_wait_loop(page, date, original_url, timeout=120, max_retries=3):
    print("\n⚠ Checking page state...\n")

    retries = 0
    start_time = time.time()
    last_spoken = 0
    warned = False
    original_url = original_url

    while True:
        try:
            # ---------------- TIMEOUT GUARD ----------------
            if time.time() - start_time > timeout:

                if "/cdn-cgi/" in page.url:
                    print("⏳ Still on Cloudflare... extending wait")
                    start_time = time.time()
                    continue

                if retries < max_retries:
                    retries += 1
                    print(f"🔁 Timeout → retry {retries}/{max_retries}")
                    page.goto(original_url, wait_until="domcontentloaded")
                    start_time = time.time()
                    continue

                SKIPPED_LOG.append({
                    "archive_date": date.strftime("%Y-%m-%d"),
                    "url": page.url,
                    "reason": "cloudflare_timeout"
                })
                return "error"
            try:
                page.wait_for_load_state("domcontentloaded", timeout=5000)
            except:
                pass
            html = page.content()
            url = page.url

            # ---------------- CLOUDFLARE CHECK ----------------
            is_cf = (
                "/cdn-cgi/" in page.url
                or "Just a moment" in page.title()
            )

            if is_cf:
                now = time.time()

                if not warned or (now - last_spoken) > 5:
                    print("⏳ Solve the captcha...")
                    speak("Solve the captcha")
                    last_spoken = now
                    warned = True

                time.sleep(2)
                continue

            # ---------------- BLANK PAGE ----------------
            if not html or len(html.strip()) < 200:

                if retries < max_retries:
                    retries += 1
                    print(f"🔁 Blank page → retry {retries}/{max_retries}")
                    page.goto(original_url, wait_until="domcontentloaded")
                    start_time = time.time()
                    continue

                SKIPPED_LOG.append({
                    "archive_date": date.strftime("%Y-%m-%d"),
                    "url": url,
                    "reason": "blank_page"
                })
                print(f"⚠ Blank page logged for {date}\n")
                return "blank"

            # ---------------- NORMAL PAGE ----------------
            try:
                page.wait_for_load_state("domcontentloaded", timeout=15000)
            except:
                pass

            print("✓ Page loaded normally. Stabilising...\n")

            page.wait_for_timeout(2000)
            try:
                page.reload(wait_until="domcontentloaded", timeout=15000)
            except Exception as e:
                print(f"⚠ Reload skipped: {str(e)[:60]}")

            speak("Page loaded normally")
            return "ok"


        except Exception as e:
            err = str(e)

            try:
                current_url = page.url
            except:
                current_url = original_url

            print(f"\n🚨 Exception: {err[:80]}")

            # ---------------- SAFE NAVIGATION ERRORS ----------------
            transient_errors = (
                "Execution context was destroyed",
                "Navigation interrupted",
                "Cannot find context",
                "Target closed",
                "Frame was detached",
                "Navigation to",
                "Page.goto: Navigation to"
            )

            if any(te in err for te in transient_errors):
                print("🔁 Navigation in progress → waiting...")
                #time.sleep(2)

                try:
                    page.wait_for_load_state("domcontentloaded", timeout=10000)
                except:
                    pass

                continue  # retry loop safely

            # ---------------- REAL RETRY ----------------
            if retries < max_retries:
                retries += 1
                print(f"🔁 Retrying {retries}/{max_retries}")
                time.sleep(2)
                page.goto(original_url, wait_until="commit", timeout=60000)
                start_time = time.time()
                continue

            SKIPPED_LOG.append({
                "archive_date": date.strftime("%Y-%m-%d"),
                "url": current_url,
                "reason": f"exception: {err}"
            })

            return "error"



def fetch_publish_time(page, url, date, retries=2):
    """Fetch publish time using a single persistent page"""

    for attempt in range(retries):
        try:
            page.goto(url, wait_until="domcontentloaded", timeout=60000)

            try:
                page.wait_for_selector("div.publish-time-date", timeout=8000)
                content_loaded = True
            except:
                content_loaded = False

            if not content_loaded:
                action = cloudflare_wait_loop(page, date, url)
                if action in ("blank", "error"):
                    return None, None

                try:
                    page.wait_for_selector("div.publish-time-date", timeout=10000)
                except:
                    return None, None

            el = page.query_selector("div.publish-time-date")
            text = el.inner_text().strip() if el else None

            soup = BeautifulSoup(page.content(), "html.parser")
            meta = soup.find("meta", attrs={"name": "publish-date"})
            text2 = meta["content"] if meta else None

            return text, text2

        except Exception as e:
            print(f"  (fetch error: {str(e)[:30]})")

            if attempt == retries - 1:
                return None, None





def main():
    RESTART_EVERY = 50  # Restart browser every 50 dates
    
    print("\n" + "="*70)
    print("HINDU BUSINESS LINE SCRAPER (DATE-WISE, SAFE MODE)")
    print("="*70 + "\n")

    # Get date range ONCE
    start = datetime.strptime(input("Enter Start date [2022-01-01]: ") or "2022-01-01", "%Y-%m-%d")
    end = datetime.strptime(input("Enter End date [2025-12-31]: ") or "2025-12-31", "%Y-%m-%d")
    
    print(f"\nUsing profile: {PROFILE_DIR}")
    print(f"Browser will restart every {RESTART_EVERY} dates for memory cleanup\n")

    out = f"hbl_articles_{start:%Y%m%d}_{end:%Y%m%d}.csv"
    
    # Check for existing progress
    cur = start
    first_write = not os.path.exists(out) or os.path.getsize(out) == 0

    if not first_write:
        try:
            existing_df = pd.read_csv(out)
            if not existing_df.empty:
                last_date = pd.to_datetime(existing_df["date"], errors="coerce").max()
                if pd.notna(last_date):
                    cur = last_date + timedelta(days=1)
                    print(f"⏯ Resuming from {cur.date()}")
        except Exception:
            print("⚠ CSV unreadable → starting fresh append")

    day_count = 0
    total_days = (end - cur).days + 1
    
    # ========================================================================
    # OUTER LOOP: Browser restart every RESTART_EVERY dates
    # ========================================================================
    while cur <= end:
        dates_in_session = 0
        
        print(f"\n{'='*70}")
        print(f"🚀 BROWSER SESSION START (from {cur.date()})")
        print(f"{'='*70}\n")
        
        # ====================================================================
        # BROWSER CONTEXT: Auto-closes and frees memory at end of block
        # ====================================================================
        with Camoufox(
            headless=False,
            persistent_context=True,
            user_data_dir=PROFILE_DIR,
            os="windows",
            i_know_what_im_doing=True
        ) as browser:
            
            context = browser
            archive_page = context.new_page()
            article_page = context.new_page()
            
            # ================================================================
            # INNER LOOP: Scrape dates until restart threshold
            # ================================================================
            while cur <= end and dates_in_session < RESTART_EVERY:
                day_count += 1
                dates_in_session += 1
                
                # Progress log
                with open("progress.log", "a") as f:
                    f.write(f"{cur.date()}\n")
                
                print(f"\n[{day_count}/{total_days}] {cur.date()} ({cur.strftime('%A')})")
                
                # -------------------------------------------------------------
                # 1. SCRAPE ARCHIVE (FULL DAY)
                # -------------------------------------------------------------
                day_rows = scrape_date(archive_page, cur)
                
                if not day_rows:
                    print("  ⊘ Skipped")
                    cur += timedelta(days=1)
                    continue
                
                print(f"  ✓ Scraped {len(day_rows)} raw articles")
                
                # -------------------------------------------------------------
                # 2. FILTER (NIFTY)
                # -------------------------------------------------------------
                df_day = pd.DataFrame(day_rows).drop_duplicates(subset=["url"])
                df_day = df_day[df_day.apply(is_nifty_relevant, axis=1)]
                
                if df_day.empty:
                    print("  ⏭ No NIFTY-relevant articles")
                    cur += timedelta(days=1)
                    continue
                
                df_day["updated_time"] = None
                df_day["publish_time"] = None
                print(f"  ✓ NIFTY relevant: {len(df_day)}")
                
                # -------------------------------------------------------------
                # 3. FETCH PUBLISH TIME (FILTERED ONLY)
                # -------------------------------------------------------------
                print("  Fetching publish times...")
                
                for i, row in enumerate(df_day.itertuples(), 1):
                    print(f"    ⏳ {i}/{len(df_day)}", end="\r", flush=True)
                    upd_time, pub_time = fetch_publish_time(article_page, row.url, cur)
                    df_day.at[row.Index, "updated_time"] = upd_time
                    df_day.at[row.Index, "publish_time"] = pub_time
                    time.sleep(random.uniform(1, 2))
                
                print(f"\n  ✓ Publish time done")
                
                # -------------------------------------------------------------
                # 4. SAVE IMMEDIATELY (APPEND)
                # -------------------------------------------------------------
                df_day.to_csv(
                    out,
                    mode="w" if first_write else "a",
                    header=first_write,
                    index=False
                )
                
                first_write = False
                print(f"  💾 Saved {len(df_day)} records")
                
                # Save skipped dates
                skip = "skipped_dates.csv"
                fw = not os.path.exists(skip) or os.path.getsize(skip) == 0
                
                if SKIPPED_LOG:
                    pd.DataFrame(SKIPPED_LOG).to_csv(
                        skip,
                        mode="w" if fw else "a",
                        header=fw,
                        index=False
                    )
                    SKIPPED_LOG.clear()
                
                # -------------------------------------------------------------
                # 5. GARBAGE COLLECTION (Every 10 dates)
                # -------------------------------------------------------------
                if dates_in_session % 10 == 0:
                    gc.collect()
                    print(f"  🧹 Memory cleanup (GC)")
                
                cur += timedelta(days=1)
            
            # End of inner loop
        # Browser auto-closes here! Memory freed! 🎉
        
        # ====================================================================
        # BROWSER RESTART MESSAGE
        # ====================================================================
        if cur <= end:
            print(f"\n{'='*70}")
            print(f"🔄 BROWSER RESTARTED")
            print(f"{'='*70}")
            print(f"  Processed: {dates_in_session} dates in this session")
            print(f"  Remaining: {(end - cur).days + 1} dates")
            print(f"  Next: {cur.date()}")
            print(f"  Memory freed! ✅")
            print(f"{'='*70}\n")
            
            time.sleep(5)  # Let system cleanup
            
            # Force cleanup
            gc.collect()
    
    # ========================================================================
    # FINAL SUMMARY
    # ========================================================================
    print("\n" + "="*70)
    print("SCRAPING COMPLETE ✓")
    print("="*70)
    print(f"Total dates processed: {day_count}")
    print(f"Saved to: {out}")
    
    skip = "skipped_dates.csv"
    if os.path.exists(skip):
        try:
            skipped_count = len(pd.read_csv(skip))
            print(f"Dates skipped: {skipped_count}")
        except:
            print(f"Dates skipped: (check {skip})")
    else:
        print(f"Dates skipped: 0")
    
    print("="*70 + "\n")


if __name__ == "__main__":
    main()
