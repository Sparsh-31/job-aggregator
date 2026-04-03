import requests
try:
    import cloudscraper
    USE_CLOUDSCRAPER = True
except ImportError:
    USE_CLOUDSCRAPER = False
    print("Warning: cloudscraper not installed. Install it with: pip install cloudscraper")
    print("Falling back to requests with improved headers...")

from bs4 import BeautifulSoup
from urllib.parse import urljoin, urlparse
import os
import time
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from threading import Lock
from queue import Queue, Empty
import re

# Thread-safe session creation
def create_session():
    """Create a new session for each thread."""
    if USE_CLOUDSCRAPER:
        session = cloudscraper.create_scraper()
    else:
        session = requests.Session()
        session.headers.update({
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.5",
            "Accept-Encoding": "gzip, deflate, br",
            "Connection": "keep-alive",
            "Upgrade-Insecure-Requests": "1",
            "Sec-Fetch-Dest": "document",
            "Sec-Fetch-Mode": "navigate",
            "Sec-Fetch-Site": "none",
            "Cache-Control": "max-age=0"
        })
    return session

# Thread-local storage for sessions
thread_local = threading.local()


def get_session():
    """Get or create a session for the current thread."""
    if not hasattr(thread_local, 'session'):
        thread_local.session = create_session()
    return thread_local.session


def sanitize_folder_name(url):
    """Create a safe folder name from URL."""
    parsed = urlparse(url)
    # Use domain and path, replace invalid characters
    folder_name = parsed.netloc.replace('.', '_')
    if parsed.path and parsed.path != '/':
        path_part = re.sub(r'[^\w\-_]', '_', parsed.path.strip('/'))
        if path_part:
            folder_name = f"{folder_name}_{path_part}"
    return folder_name


def is_video_url(url):
    """Check if URL contains '/video' (case-insensitive) in the path."""
    parsed = urlparse(url)
    path_lower = parsed.path.lower()
    return '/video' in path_lower


def scrape(url, output_folder, visited, visited_lock, page_counter, counter_lock):
    """Fetch page HTML and extract text."""
    session = get_session()
    try:
        print(f"[Thread {threading.current_thread().name}] Scraping: {url}")

        # Use shorter timeout and add connection timeout
        response = session.get(url, timeout=(5, 10))  # (connect timeout, read timeout)
        response.raise_for_status()
        
        # Check if we got Cloudflare challenge page
        if "Just a moment" in response.text or "Enable JavaScript" in response.text:
            print(f"Warning: Cloudflare challenge detected for {url}")
            print("Consider installing cloudscraper: pip install cloudscraper")
            return []
        
        soup = BeautifulSoup(response.text, "html.parser")

        # Extract readable text (remove scripts/styles)
        for tag in soup(["script", "style"]):
            tag.decompose()

        text = soup.get_text(separator="\n", strip=True)

        # Save text to file inside output folder
        os.makedirs(output_folder, exist_ok=True)
        with counter_lock:
            page_num = page_counter[0]
            page_counter[0] += 1
        file_path = os.path.join(output_folder, f"{page_num}.txt")
        with open(file_path, "w", encoding="utf-8") as f:
            f.write("URL: " + url + "\n\n" + text)
        
        print(f"[Thread {threading.current_thread().name}] Saved page {page_num}: {url}")

        # Collect internal links and filter out URLs containing '/video'
        links = [urljoin(url, a.get("href")) for a in soup.find_all("a", href=True)]
        # Remove links that contain '/video' in the path
        filtered_links = []
        for link in links:
            if not is_video_url(link):
                filtered_links.append(link)
        return filtered_links

    except requests.exceptions.Timeout:
        print(f"Timeout at {url}")
        return []
    except requests.exceptions.RequestException as e:
        print(f"Request failed at {url}: {e}")
        return []
    except Exception as e:
        print(f"Failed at {url}: {e}")
        return []


def crawl_worker(url_queue, max_pages, output_folder, visited, visited_lock, page_counter, counter_lock, domain):
    """Worker function that processes URLs from the queue."""
    while True:
        try:
            # Get URL from queue with timeout
            try:
                url = url_queue.get(timeout=10)
            except Empty:
                # Check if we've reached max pages or queue is empty
                with visited_lock:
                    if len(visited) >= max_pages or url_queue.empty():
                        break
                continue
            
            # Check if we should stop
            if url is None:
                url_queue.task_done()
                break
            
            with visited_lock:
                if len(visited) >= max_pages or url in visited:
                    url_queue.task_done()
                    continue
                visited.add(url)

            # Check if URL contains '/video' in the path (case-insensitive)
            if is_video_url(url):
                print(f"Skipping URL containing '/video': {url}")
                url_queue.task_done()
                continue

            parsed_url = urlparse(url)
            if domain not in parsed_url.netloc:
                url_queue.task_done()
                continue  # avoid external websites

            links = scrape(url, output_folder, visited, visited_lock, page_counter, counter_lock)

            # Add new links to queue
            with visited_lock:
                if len(visited) < max_pages:
                    for link in links:
                        if link not in visited:
                            try:
                                url_queue.put_nowait(link)
                            except:
                                pass  # Queue full, skip this link
            
            url_queue.task_done()
            time.sleep(0.1)  # Small delay to avoid server overload
            
        except Exception as e:
            print(f"Error in crawl worker: {e}")
            try:
                url_queue.task_done()
            except:
                pass
            continue


def process_url(start_url, max_pages=20000000, max_workers=20):
    """Process a single start URL with multi-threading using queue-based approach."""
    # Extract domain from start URL
    parsed = urlparse(start_url)
    domain = parsed.netloc
    
    print(f"\n{'='*60}")
    print(f"Starting crawl for: {start_url}")
    print(f"Domain: {domain}")
    print(f"Max pages: {max_pages}, Max workers: {max_workers}")
    print(f"{'='*60}\n")
    
    # Create output folder for this URL
    folder_name = sanitize_folder_name(start_url)
    output_folder = os.path.join("scraped_pages", folder_name)
    os.makedirs(output_folder, exist_ok=True)
    
    # Thread-safe data structures
    visited = set()
    visited_lock = Lock()
    page_counter = [0]  # Use list to allow modification in nested functions
    counter_lock = Lock()
    
    # Create URL queue
    url_queue = Queue()
    url_queue.put(start_url)
    
    # Create worker threads
    workers = []
    for i in range(max_workers):
        worker = threading.Thread(
            target=crawl_worker,
            args=(url_queue, max_pages, output_folder, visited, visited_lock, page_counter, counter_lock, domain),
            daemon=True
        )
        worker.start()
        workers.append(worker)
    
    # Monitor progress and wait for completion
    last_count = 0
    no_progress_count = 0
    while True:
        time.sleep(2)
        with visited_lock:
            current_count = len(visited)
            queue_size = url_queue.qsize()
        
        # Check if we've reached max pages
        if current_count >= max_pages:
            print(f"Reached max pages ({max_pages}), stopping...")
            break
        
        # Check if queue is empty and no progress
        if queue_size == 0:
            if current_count == last_count:
                no_progress_count += 1
                if no_progress_count >= 3:  # No progress for 6 seconds
                    print("No new URLs to process, stopping...")
                    break
            else:
                no_progress_count = 0
        else:
            no_progress_count = 0
        
        last_count = current_count
        print(f"Progress: {current_count}/{max_pages} pages, Queue: {queue_size} URLs")
    
    # Signal workers to stop
    for _ in range(max_workers):
        try:
            url_queue.put_nowait(None)
        except:
            pass
    
    # Wait for all workers to finish
    for worker in workers:
        worker.join(timeout=5)
    
    print(f"\n{'='*60}")
    print(f"Completed crawling: {start_url}")
    print(f"Total pages scraped: {len(visited)}")
    print(f"Files saved in: {os.path.abspath(output_folder)}")
    print(f"{'='*60}\n")
    
    return len(visited)


if __name__ == "__main__":
    # Multiple start URLs - add your URLs here
    start_urls = [
      "https://careers.salesforce.com/"
    ]
    
    max_pages_per_url = 200000000  # Maximum pages to scrape per URL
    max_workers = 15  # Number of concurrent threads per website
    max_parallel_sites = len(start_urls)  # Process all websites simultaneously
    
    print(f"Processing {len(start_urls)} URL(s) simultaneously")
    print(f"Each website will use {max_workers} worker threads")
    print(f"Max pages per website: {max_pages_per_url}")
    print(f"{'='*60}\n")
    
    total_scraped = 0
    # Process all URLs in parallel using ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=max_parallel_sites) as site_executor:
        futures = {}
        for start_url in start_urls:
            future = site_executor.submit(process_url, start_url, max_pages_per_url, max_workers)
            futures[future] = start_url
        
        # Wait for all websites to complete
        for future in as_completed(futures):
            start_url = futures[future]
            try:
                count = future.result()
                total_scraped += count
            except Exception as e:
                print(f"Error processing {start_url}: {e}")
    
    print(f"\n{'='*60}")
    print(f"All URLs processed!")
    print(f"Total pages scraped across all URLs: {total_scraped}")
    print(f"All files saved in: {os.path.abspath('scraped_pages')}/")
    print(f"{'='*60}\n")

