#!/usr/bin/env python3
"""
Janitor AI / Janny AI / Chub AI Card Downloader
Lightweight GUI tool to download character cards (PNG with embedded JSON or standalone JSON)
With auto-troubleshooting for connection issues (Pure Python - No external DNS libs)
"""

import tkinter as tk
from tkinter import ttk, filedialog, messagebox, scrolledtext
import asyncio
import aiohttp
import json
import os
import re
import ssl
import socket
import struct
import random
from pathlib import Path
from io import BytesIO
try:
    from PIL import Image
    PIL_AVAILABLE = True
except ImportError:
    PIL_AVAILABLE = False


# Alternative DNS servers to try if default fails
ALTERNATIVE_DNS = [
    ("8.8.8.8", 53),       # Google
    ("1.1.1.1", 53),       # Cloudflare
    ("9.9.9.9", 53),       # Quad9
    ("208.67.222.222", 53) # OpenDNS
]


class PurePythonDNSResolver:
    """Simple asynchronous DNS resolver using public DNS servers over UDP (No external libs)"""
    
    @staticmethod
    def build_dns_query(domain):
        transaction_id = random.randint(0, 65535)
        flags = 0x0100  # Standard query with recursion desired
        questions = 1
        
        header = struct.pack('>HHHHHH', transaction_id, flags, questions, 0, 0, 0)
        
        query_body = b''
        for part in domain.split('.'):
            query_body += struct.pack('B', len(part)) + part.encode('utf-8')
        query_body += b'\x00'
        query_body += struct.pack('>HH', 1, 1)  # Type A, Class IN
        
        return header + query_body

    @staticmethod
    def parse_dns_response(data):
        if len(data) < 12:
            return None
        try:
            offset = 12
            while offset < len(data) and data[offset] != 0:
                length = data[offset]
                offset += length + 1
            offset += 5  # Null terminator + QTYPE + QCLASS
            if offset + 10 <= len(data):
                rdata_len = struct.unpack('>H', data[offset+8:offset+10])[0]
                if rdata_len == 4 and offset + 10 + 4 <= len(data):
                    ip_bytes = data[offset+10:offset+14]
                    return '.'.join(map(str, ip_bytes))
        except Exception:
            pass
        return None

    @classmethod
    async def resolve_async(cls, domain):
        """Try to resolve domain using public DNS servers."""
        query = cls.build_dns_query(domain)
        loop = asyncio.get_event_loop()
        
        for server_ip, port in ALTERNATIVE_DNS:
            try:
                sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                sock.setblocking(False)
                
                await loop.sock_connect(sock, (server_ip, port))
                await loop.sock_sendall(sock, query)
                
                try:
                    data = await asyncio.wait_for(loop.sock_recv(sock, 512), timeout=2.0)
                    ip = cls.parse_dns_response(data)
                    sock.close()
                    if ip:
                        return ip
                except asyncio.TimeoutError:
                    pass
                finally:
                    try: sock.close()
                    except: pass
            except Exception:
                continue
        return None


class ConnectionTroubleshooter:
    """Auto-troubleshoot connection issues"""
    
    @staticmethod
    def test_dns_resolution(hostname):
        try:
            socket.gethostbyname(hostname)
            return True, "DNS resolution OK"
        except socket.gaierror as e:
            return False, f"DNS resolution failed: {e}"
    
    @staticmethod
    async def try_alternative_dns_async(hostname):
        """Try resolving with alternative DNS servers (async, no external libs)"""
        ip = await PurePythonDNSResolver.resolve_async(hostname)
        if ip:
            return True, f"Resolved via custom DNS: {ip}"
        return False, "All alternative DNS servers failed"
    
    @staticmethod
    def get_ssl_context(verify=True):
        if verify:
            return ssl.create_default_context()
        else:
            ctx = ssl.create_default_context()
            ctx.check_hostname = False
            ctx.verify_mode = ssl.CERT_NONE
            return ctx


class MultiSiteDownloader:
    """Support for multiple character card sites"""
    
    SITES = {
        'janitor': {
            'name': 'Janitor AI',
            'domains': ['janitorai.com', 'jannyai.com'],
            'api_url': 'https://api.janitor.ai/v1/characters/{char_id}',
            'patterns': [
                r'(?:janitorai|jannyai)\.com/characters/([a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12})',
                r'(?:janitorai|jannyai)\.com/c/([\w-]+)',
            ]
        },
        'chub': {
            'name': 'Chub AI',
            'domains': ['chub.ai', 'www.chub.ai'],
            'api_url': 'https://api.chub.ai/api/characters/{char_id}',
            'patterns': [
                r'chub\.ai/characters/([\w.-]+)',
                r'chub\.ai/c/([\w.-]+)',
                r'chub\.ai/profile/[\w.-]+/([\w.-]+)',
            ]
        }
    }
    
    @classmethod
    def detect_site(cls, url):
        url_lower = url.lower()
        for site_key, site_info in cls.SITES.items():
            for domain in site_info['domains']:
                if domain in url_lower:
                    return site_key
        return None
    
    @classmethod
    def extract_character_id(cls, url):
        site = cls.detect_site(url)
        if not site:
            for site_info in cls.SITES.values():
                for pattern in site_info['patterns']:
                    match = re.search(pattern, url, re.IGNORECASE)
                    if match:
                        return match.group(1), site_info['api_url']
            return None, None
        
        site_info = cls.SITES[site]
        for pattern in site_info['patterns']:
            match = re.search(pattern, url, re.IGNORECASE)
            if match:
                return match.group(1), site_info['api_url']
        
        return None, None


class JanitorAIDownloader:
    def __init__(self, root):
        self.root = root
        self.root.title("Janitor/Chub AI Card Downloader")
        self.root.geometry("750x550")
        
        self.download_folder = Path.home() / "Downloads" / "character_cards"
        self.download_folder.mkdir(parents=True, exist_ok=True)
        
        self.use_ssl_verification = True
        self.troubleshoot_mode = False
        
        self.setup_ui()
    
    def setup_ui(self):
        main_frame = ttk.Frame(self.root, padding="10")
        main_frame.grid(row=0, column=0, sticky=(tk.W, tk.E, tk.N, tk.S))
        
        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(0, weight=1)
        main_frame.columnconfigure(0, weight=1)
        main_frame.rowconfigure(2, weight=1)
        
        title_label = ttk.Label(main_frame, text="Janitor/Chub AI Card Downloader", font=('Arial', 14, 'bold'))
        title_label.grid(row=0, column=0, pady=(0, 10))
        
        instr_label = ttk.Label(main_frame, text="Paste character URLs (one per line):")
        instr_label.grid(row=1, column=0, sticky=tk.W)
        
        self.url_text = scrolledtext.ScrolledText(main_frame, height=15, width=80)
        self.url_text.grid(row=2, column=0, sticky=(tk.W, tk.E, tk.N, tk.S), pady=5)
        
        folder_frame = ttk.Frame(main_frame)
        folder_frame.grid(row=3, column=0, sticky=(tk.W, tk.E), pady=5)
        folder_frame.columnconfigure(1, weight=1)
        
        ttk.Label(folder_frame, text="Download to:").grid(row=0, column=0, padx=(0, 5))
        self.folder_var = tk.StringVar(value=str(self.download_folder))
        folder_entry = ttk.Entry(folder_frame, textvariable=self.folder_var, state='readonly')
        folder_entry.grid(row=0, column=1, sticky=(tk.W, tk.E), padx=(0, 5))
        
        browse_btn = ttk.Button(folder_frame, text="Browse...", command=self.browse_folder)
        browse_btn.grid(row=0, column=2)
        
        options_frame = ttk.Frame(main_frame)
        options_frame.grid(row=4, column=0, sticky=(tk.W, tk.E), pady=5)
        
        self.ssl_var = tk.BooleanVar(value=True)
        ssl_check = ttk.Checkbutton(options_frame, text="Verify SSL certificates", 
                                     variable=self.ssl_var, command=self.toggle_ssl)
        ssl_check.grid(row=0, column=0, padx=5)
        
        self.troubleshoot_var = tk.BooleanVar(value=True)
        troubleshoot_check = ttk.Checkbutton(options_frame, text="Auto-troubleshoot on failure", 
                                              variable=self.troubleshoot_var)
        troubleshoot_check.grid(row=0, column=1, padx=5)
        
        progress_frame = ttk.Frame(main_frame)
        progress_frame.grid(row=5, column=0, sticky=(tk.W, tk.E), pady=10)
        progress_frame.columnconfigure(1, weight=1)
        
        self.progress_var = tk.StringVar(value="Ready")
        ttk.Label(progress_frame, textvariable=self.progress_var).grid(row=0, column=0, padx=(0, 5))
        
        self.progress_bar = ttk.Progressbar(progress_frame, mode='indeterminate')
        self.progress_bar.grid(row=0, column=1, sticky=(tk.W, tk.E))
        
        btn_frame = ttk.Frame(main_frame)
        btn_frame.grid(row=6, column=0, sticky=tk.E)
        
        self.download_btn = ttk.Button(btn_frame, text="Download", command=self.start_download)
        self.download_btn.grid(row=0, column=0, padx=5)
        
        clear_btn = ttk.Button(btn_frame, text="Clear", command=self.clear_urls)
        clear_btn.grid(row=0, column=1, padx=5)
        
        test_btn = ttk.Button(btn_frame, text="Test Connection", command=self.test_connection)
        test_btn.grid(row=0, column=2, padx=5)
        
        log_frame = ttk.LabelFrame(main_frame, text="Log", padding="5")
        log_frame.grid(row=7, column=0, sticky=(tk.W, tk.E, tk.N, tk.S), pady=5)
        log_frame.columnconfigure(0, weight=1)
        log_frame.rowconfigure(0, weight=1)
        
        self.log_text = scrolledtext.ScrolledText(log_frame, height=8, width=80, state='disabled')
        self.log_text.grid(row=0, column=0, sticky=(tk.W, tk.E, tk.N, tk.S))
    
    def toggle_ssl(self):
        self.use_ssl_verification = self.ssl_var.get()
    
    def browse_folder(self):
        folder = filedialog.askdirectory(initialdir=self.download_folder)
        if folder:
            self.download_folder = Path(folder)
            self.folder_var.set(str(self.download_folder))
    
    def clear_urls(self):
        self.url_text.delete(1.0, tk.END)
        self.log_text.config(state='normal')
        self.log_text.delete(1.0, tk.END)
        self.log_text.config(state='disabled')
        self.progress_var.set("Ready")
    
    def log(self, message):
        self.log_text.config(state='normal')
        self.log_text.insert(tk.END, message + "\n")
        self.log_text.see(tk.END)
        self.log_text.config(state='disabled')
    
    def test_connection(self):
        self.log("Testing connections...")
        
        def run_test():
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            try:
                loop.run_until_complete(self._test_connections_async())
            finally:
                loop.close()
        
        run_test()
    
    async def _test_connections_async(self):
        sites_to_test = [
            ("Janitor AI API", "https://api.janitor.ai/v1/characters"),
            ("Chub AI API", "https://api.chub.ai/api/characters"),
        ]
        
        for site_name, url in sites_to_test:
            self.log(f"Testing {site_name}...")
            
            from urllib.parse import urlparse
            parsed = urlparse(url)
            hostname = parsed.hostname
            
            dns_ok, dns_msg = ConnectionTroubleshooter.test_dns_resolution(hostname)
            if dns_ok:
                self.log(f"  ✓ DNS: {dns_msg}")
            else:
                self.log(f"  ✗ DNS: {dns_msg}")
                alt_ok, alt_msg = await ConnectionTroubleshooter.try_alternative_dns_async(hostname)
                if alt_ok:
                    self.log(f"  → Alternative DNS: {alt_msg}")
                else:
                    self.log(f"  ✗ Alternative DNS: {alt_msg}")
            
            try:
                connector = aiohttp.TCPConnector(ssl=not self.use_ssl_verification)
                async with aiohttp.ClientSession(connector=connector) as session:
                    async with session.get(url, timeout=10) as response:
                        self.log(f"  ✓ HTTP: {site_name} responded with {response.status}")
            except Exception as e:
                self.log(f"  ✗ HTTP: {site_name} failed - {e}")
                
                if self.use_ssl_verification:
                    self.log("  → Trying without SSL verification...")
                    try:
                        connector = aiohttp.TCPConnector(ssl=False)
                        async with aiohttp.ClientSession(connector=connector) as session:
                            async with session.get(url, timeout=10) as response:
                                self.log(f"  ⚠ Works without SSL verification (insecure)")
                    except Exception as e2:
                        self.log(f"  ✗ Still failed: {e2}")
        
        self.log("Connection test complete!")
    
    async def fetch_character_data(self, session, char_id, api_url_template, site_type):
        """Fetch character data from API"""
        api_url = api_url_template.format(char_id=char_id)
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            "Accept": "application/json"
        }
        try:
            async with session.get(api_url, headers=headers, timeout=30) as response:
                if response.status == 200:
                    return await response.json()
                else:
                    return {"error": f"HTTP {response.status}"}
        except Exception as e:
            return {"error": str(e)}
    
    async def fetch_chub_character(self, session, url, char_id):
        """Fetch character data from Chub AI (scrape from page)"""
        headers = {"User-Agent": "Mozilla/5.0"}
        try:
            async with session.get(url, headers=headers, timeout=30) as response:
                if response.status == 200:
                    html = await response.text()
                    match = re.search(r'<script id="__NEXT_DATA__" type="application/json">(.*?)</script>', html)
                    if match:
                        try:
                            json_data = json.loads(match.group(1))
                            props = json_data.get('props', {})
                            page_props = props.get('pageProps', {})
                            char_data = page_props.get('character') or page_props.get('data')
                            if char_data:
                                return char_data
                        except json.JSONDecodeError:
                            pass
        except Exception as e:
            pass
        return {"error": "Could not extract data from Chub page"}
    
    async def download_image(self, session, image_url, save_path, char_data=None):
        """Download image and optionally save JSON"""
        headers = {"User-Agent": "Mozilla/5.0"}
        
        if not image_url.startswith('http'):
            if 'janitor' in image_url.lower() or 'api.janitor' in image_url:
                pass  # Already full URL
            else:
                image_url = "https://" + image_url.lstrip('/')
        
        try:
            async with session.get(image_url, headers=headers, timeout=30) as response:
                if response.status != 200:
                    return False, f"Failed to download image: HTTP {response.status}"
                
                image_data = await response.read()
                
                with open(save_path, 'wb') as f:
                    f.write(image_data)
                
                # Save JSON separately
                if char_data:
                    json_path = save_path.with_suffix('.json')
                    with open(json_path, 'w', encoding='utf-8') as f:
                        json.dump(char_data, f, indent=2, ensure_ascii=False)
                
                return True, "Saved PNG + JSON"
        except Exception as e:
            return False, str(e)
    
    async def process_url(self, session, url):
        """Process a single URL"""
        site = MultiSiteDownloader.detect_site(url)
        if not site:
            return False, f"Unknown site: {url}"
        
        char_id, api_url_template = MultiSiteDownloader.extract_character_id(url)
        if not char_id:
            return False, f"Could not extract ID from: {url}"
        
        self.log(f"⏳ Fetching: {char_id} ({MultiSiteDownloader.SITES[site]['name']})")
        
        # Fetch character data
        if site == 'chub':
            char_data = await self.fetch_chub_character(session, url, char_id)
        else:
            char_data = await self.fetch_character_data(session, char_id, api_url_template, site)
        
        if 'error' in char_data:
            return False, char_data['error']
        
        # Get image URL and name
        image_url = None
        name = char_id
        
        if site == 'janitor':
            c = char_data.get('character', char_data)
            name = c.get('name', char_id)
            image_url = c.get('image')
        elif site == 'chub':
            name = char_data.get('name', char_id)
            image_url = char_data.get('image') or char_data.get('avatar') or char_data.get('thumbnail')
        
        # Sanitize name
        safe_name = re.sub(r'[<>:"/\\|?*]', '_', name)
        base_path = self.download_folder / f"{safe_name}_{char_id}"
        
        # Download image
        if image_url:
            success, msg = await self.download_image(session, image_url, base_path.with_suffix('.png'), char_data)
            if not success:
                # If image fails, just save JSON
                json_path = base_path.with_suffix('.json')
                with open(json_path, 'w', encoding='utf-8') as f:
                    json.dump(char_data, f, indent=2, ensure_ascii=False)
                return True, f"Saved JSON only (image failed: {msg})"
            return True, msg
        else:
            # No image, save JSON only
            json_path = base_path.with_suffix('.json')
            with open(json_path, 'w', encoding='utf-8') as f:
                json.dump(char_data, f, indent=2, ensure_ascii=False)
            return True, "Saved JSON (no image)"
    
    async def download_with_retry(self, session, url, max_retries=2):
        """Download with auto-troubleshooting retry"""
        last_error = None
        
        for attempt in range(max_retries + 1):
            try:
                return await self.process_url(session, url)
            except aiohttp.ClientConnectorError as e:
                last_error = e
                if "getaddrinfo failed" in str(e) and self.troubleshoot_var.get() and attempt < max_retries:
                    self.log(f"🔧 DNS Failed. Attempting auto-fix (attempt {attempt + 2}/{max_retries + 1})...")
                    
                    # Extract hostname
                    from urllib.parse import urlparse
                    parsed = urlparse(url)
                    hostname = parsed.hostname
                    
                    if hostname:
                        ip = await PurePythonDNSResolver.resolve_async(hostname)
                        if ip:
                            self.log(f"🔧 Resolved {hostname} to {ip}. Retrying...")
                            
                            # Create connector with forced IP
                            class ForcedIPConnector(aiohttp.TCPConnector):
                                async def _resolve_host(self, host, port, traces=None):
                                    return [{'hostname': host, 'host': ip, 'port': port, 'family': socket.AF_INET}]
                            
                            connector = ForcedIPConnector(ssl=not self.use_ssl_verification)
                            async with aiohttp.ClientSession(connector=connector) as retry_session:
                                try:
                                    return await self.process_url(retry_session, url)
                                except Exception as retry_e:
                                    last_error = retry_e
                                    continue
                break
            except Exception as e:
                last_error = e
                break
        
        return False, str(last_error)
    
    async def download_all(self, urls):
        """Download all URLs"""
        self.log(f"Starting download of {len(urls)} character(s)...")
        self.log("────────────────────────────────────────")
        
        ssl_val = not self.use_ssl_verification
        connector = aiohttp.TCPConnector(ssl=ssl_val)
        
        success_count = 0
        fail_count = 0
        
        async with aiohttp.ClientSession(connector=connector) as session:
            for url in urls:
                success, msg = await self.download_with_retry(session, url)
                if success:
                    self.log(f"✅ Success: {msg}")
                    success_count += 1
                else:
                    self.log(f"❌ Failed: {msg}")
                    fail_count += 1
        
        self.log("────────────────────────────────────────")
        self.log(f"Finished! {success_count} succeeded, {fail_count} failed")
    
    def start_download(self):
        urls = [line.strip() for line in self.url_text.get(1.0, tk.END).splitlines() if line.strip()]
        if not urls:
            messagebox.showwarning("Warning", "Please enter at least one URL.")
            return
        
        self.download_btn.config(state='disabled')
        self.progress_var.set("Downloading...")
        self.progress_bar.start()
        
        def run_download():
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            try:
                loop.run_until_complete(self.download_all(urls))
            finally:
                loop.close()
                self.root.after(0, self.download_complete)
        
        import threading
        threading.Thread(target=run_download, daemon=True).start()
    
    def download_complete(self):
        self.download_btn.config(state='normal')
        self.progress_var.set("Ready")
        self.progress_bar.stop()


if __name__ == "__main__":
    root = tk.Tk()
    app = JanitorAIDownloader(root)
    root.mainloop()
