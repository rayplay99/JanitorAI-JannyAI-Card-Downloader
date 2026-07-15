#!/usr/bin/env python3
"""
Janitor AI / Janny AI / Chub AI Card Downloader
Lightweight GUI tool to download character cards (PNG with embedded JSON or standalone JSON)
With auto-troubleshooting for connection issues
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
import dns.resolver
from pathlib import Path
from io import BytesIO
try:
    from PIL import Image
    PIL_AVAILABLE = True
except ImportError:
    PIL_AVAILABLE = False


# Alternative DNS servers to try if default fails
ALTERNATIVE_DNS = [
    "8.8.8.8",      # Google
    "1.1.1.1",      # Cloudflare
    "9.9.9.9",      # Quad9
    "208.67.222.222"  # OpenDNS
]


class ConnectionTroubleshooter:
    """Auto-troubleshoot connection issues"""
    
    @staticmethod
    def test_dns_resolution(hostname):
        """Test if hostname can be resolved"""
        try:
            socket.gethostbyname(hostname)
            return True, "DNS resolution OK"
        except socket.gaierror as e:
            return False, f"DNS resolution failed: {e}"
    
    @staticmethod
    def try_alternative_dns(hostname):
        """Try resolving with alternative DNS servers"""
        for dns_server in ALTERNATIVE_DNS:
            try:
                resolver = dns.resolver.Resolver()
                resolver.nameservers = [dns_server]
                resolver.lifetime = 5
                answers = resolver.resolve(hostname, 'A')
                if answers:
                    return True, f"Resolved via {dns_server}: {answers[0]}"
            except Exception:
                continue
        return False, "All alternative DNS servers failed"
    
    @staticmethod
    def get_ssl_context(verify=True):
        """Create SSL context with optional verification"""
        if verify:
            return ssl.create_default_context()
        else:
            ctx = ssl.create_default_context()
            ctx.check_hostname = False
            ctx.verify_mode = ssl.CERT_NONE
            return ctx
    
    @staticmethod
    async def test_connection(url, timeout=10):
        """Test connection to URL with different SSL settings"""
        # Try with normal SSL first
        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(url, timeout=timeout) as response:
                    return True, "Normal SSL OK", None
        except aiohttp.ClientConnectorSSLError as e:
            pass
        except Exception as e:
            pass
        
        # Try with disabled SSL verification
        try:
            connector = aiohttp.TCPConnector(ssl=False)
            async with aiohttp.ClientSession(connector=connector) as session:
                async with session.get(url, timeout=timeout) as response:
                    return True, "SSL verification disabled (insecure)", connector
        except Exception as e:
            return False, f"Connection failed: {e}", None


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
                r'character=([a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12})',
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
        """Detect which site the URL belongs to"""
        url_lower = url.lower()
        for site_key, site_info in cls.SITES.items():
            for domain in site_info['domains']:
                if domain in url_lower:
                    return site_key
        return None
    
    @classmethod
    def extract_character_id(cls, url):
        """Extract character ID from URL based on detected site"""
        site = cls.detect_site(url)
        if not site:
            # Try all patterns as fallback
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
        
        # Connection settings
        self.use_ssl_verification = True
        self.troubleshoot_mode = False
        
        self.setup_ui()
    
    def setup_ui(self):
        # Main frame
        main_frame = ttk.Frame(self.root, padding="10")
        main_frame.grid(row=0, column=0, sticky=(tk.W, tk.E, tk.N, tk.S))
        
        # Configure grid weights
        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(0, weight=1)
        main_frame.columnconfigure(0, weight=1)
        main_frame.rowconfigure(2, weight=1)
        
        # Title
        title_label = ttk.Label(main_frame, text="Janitor/Chub AI Card Downloader", font=('Arial', 14, 'bold'))
        title_label.grid(row=0, column=0, pady=(0, 10))
        
        # Instructions
        instr_label = ttk.Label(main_frame, text="Paste character URLs (one per line):")
        instr_label.grid(row=1, column=0, sticky=tk.W)
        
        # Text area for URLs
        self.url_text = scrolledtext.ScrolledText(main_frame, height=15, width=80)
        self.url_text.grid(row=2, column=0, sticky=(tk.W, tk.E, tk.N, tk.S), pady=5)
        
        # Download folder selection
        folder_frame = ttk.Frame(main_frame)
        folder_frame.grid(row=3, column=0, sticky=(tk.W, tk.E), pady=5)
        folder_frame.columnconfigure(1, weight=1)
        
        ttk.Label(folder_frame, text="Download to:").grid(row=0, column=0, padx=(0, 5))
        self.folder_var = tk.StringVar(value=str(self.download_folder))
        folder_entry = ttk.Entry(folder_frame, textvariable=self.folder_var, state='readonly')
        folder_entry.grid(row=0, column=1, sticky=(tk.W, tk.E), padx=(0, 5))
        
        browse_btn = ttk.Button(folder_frame, text="Browse...", command=self.browse_folder)
        browse_btn.grid(row=0, column=2)
        
        # Options frame
        options_frame = ttk.Frame(main_frame)
        options_frame.grid(row=4, column=0, sticky=(tk.W, tk.E), pady=5)
        
        self.ssl_var = tk.BooleanVar(value=True)
        ssl_check = ttk.Checkbutton(options_frame, text="Verify SSL certificates", 
                                     variable=self.ssl_var, command=self.toggle_ssl)
        ssl_check.grid(row=0, column=0, padx=5)
        
        self.troubleshoot_var = tk.BooleanVar(value=False)
        troubleshoot_check = ttk.Checkbutton(options_frame, text="Auto-troubleshoot on failure", 
                                              variable=self.troubleshoot_var)
        troubleshoot_check.grid(row=0, column=1, padx=5)
        
        # Progress and buttons
        progress_frame = ttk.Frame(main_frame)
        progress_frame.grid(row=5, column=0, sticky=(tk.W, tk.E), pady=10)
        progress_frame.columnconfigure(1, weight=1)
        
        self.progress_var = tk.StringVar(value="Ready")
        ttk.Label(progress_frame, textvariable=self.progress_var).grid(row=0, column=0, padx=(0, 5))
        
        self.progress_bar = ttk.Progressbar(progress_frame, mode='indeterminate')
        self.progress_bar.grid(row=0, column=1, sticky=(tk.W, tk.E))
        
        # Button frame
        btn_frame = ttk.Frame(main_frame)
        btn_frame.grid(row=6, column=0, sticky=tk.E)
        
        self.download_btn = ttk.Button(btn_frame, text="Download", command=self.start_download)
        self.download_btn.grid(row=0, column=0, padx=5)
        
        clear_btn = ttk.Button(btn_frame, text="Clear", command=self.clear_urls)
        clear_btn.grid(row=0, column=1, padx=5)
        
        test_btn = ttk.Button(btn_frame, text="Test Connection", command=self.test_connection)
        test_btn.grid(row=0, column=2, padx=5)
        
        # Log area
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
        """Test connection to API endpoints"""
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
        """Async connection test"""
        sites_to_test = [
            ("Janitor AI API", "https://api.janitor.ai/v1/characters"),
            ("Chub AI API", "https://api.chub.ai/api/characters"),
        ]
        
        for site_name, url in sites_to_test:
            self.log(f"Testing {site_name}...")
            
            # Test DNS
            from urllib.parse import urlparse
            parsed = urlparse(url)
            hostname = parsed.hostname
            
            dns_ok, dns_msg = ConnectionTroubleshooter.test_dns_resolution(hostname)
            if dns_ok:
                self.log(f"  ✓ DNS: {dns_msg}")
            else:
                self.log(f"  ✗ DNS: {dns_msg}")
                # Try alternative DNS
                alt_ok, alt_msg = ConnectionTroubleshooter.try_alternative_dns(hostname)
                if alt_ok:
                    self.log(f"  → Alternative DNS: {alt_msg}")
                else:
                    self.log(f"  ✗ Alternative DNS: {alt_msg}")
            
            # Test HTTP connection
            try:
                connector = aiohttp.TCPConnector(ssl=not self.use_ssl_verification)
                async with aiohttp.ClientSession(connector=connector) as session:
                    async with session.get(url, timeout=10) as response:
                        self.log(f"  ✓ HTTP: {site_name} responded with {response.status}")
            except Exception as e:
                self.log(f"  ✗ HTTP: {site_name} failed - {e}")
                
                # Try without SSL verification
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
    
    async def fetch_character_data(self, session, char_id):
        """Fetch character data from Janitor AI API"""
        api_url = f"https://api.janitor.ai/v1/characters/{char_id}"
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
    
    def extract_png_with_json(self, image_url, char_data, save_path):
        """Download PNG and embed character JSON if PIL is available"""
        return asyncio.create_task(self._extract_png_with_json_async(image_url, char_data, save_path))
    
    async def _extract_png_with_json_async(self, image_url, char_data, save_path):
        """Async helper for PNG download with JSON embedding"""
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
        }
        
        async with aiohttp.ClientSession() as session:
            try:
                async with session.get(image_url, headers=headers, timeout=30) as response:
                    if response.status != 200:
                        return False, f"Failed to download image: HTTP {response.status}"
                    
                    image_data = await response.read()
                    
                    # Try to embed JSON in PNG if PIL is available
                    if PIL_AVAILABLE:
                        try:
                            img = Image.open(BytesIO(image_data))
                            output = BytesIO()
                            
                            # Prepare character data for embedding
                            char_json = json.dumps(char_data, indent=2)
                            
                            # Save with text chunk
                            img.save(output, format='PNG', pnginfo={
                                'tEXt': f'chara={char_json}'
                            } if hasattr(img, 'info') else {})
                            
                            # Fallback: just save the image if embedding fails
                            with open(save_path, 'wb') as f:
                                f.write(image_data)
                            
                            # Also save JSON separately for compatibility
                            json_path = save_path.with_suffix('.json')
                            with open(json_path, 'w', encoding='utf-8') as f:
                                json.dump(char_data, f, indent=2, ensure_ascii=False)
                            
                            return True, f"Saved PNG + JSON"
                        except Exception as e:
                            # Fallback to simple save
                            with open(save_path, 'wb') as f:
                                f.write(image_data)
                            return True, f"Saved PNG (embedding failed: {e})"
                    else:
                        # No PIL, just save image and JSON separately
                        with open(save_path, 'wb') as f:
                            f.write(image_data)
                        
                        json_path = save_path.with_suffix('.json')
                        with open(json_path, 'w', encoding='utf-8') as f:
                            json.dump(char_data, f, indent=2, ensure_ascii=False)
                        
                        return True, "Saved PNG + JSON (no PIL)"
                        
            except Exception as e:
                return False, f"Error: {str(e)}"
    
    async def download_character(self, session, url):
        """Download a single character card"""
        url = url.strip()
        if not url:
            return
        
        char_id = self.extract_character_id(url)
        if not char_id:
            self.log(f"❌ Invalid URL: {url}")
            return
        
        self.log(f"⏳ Fetching: {char_id}")
        
        # Fetch character data
        char_data = await self.fetch_character_data(session, char_id)
        
        if "error" in char_data:
            self.log(f"❌ Failed to fetch {char_id}: {char_data['error']}")
            return
        
        # Get character name and image
        char_name = char_data.get('data', {}).get('name', char_id)
        # Sanitize filename
        char_name = re.sub(r'[<>:"/\\|?*]', '_', char_name)
        
        image_url = char_data.get('data', {}).get('avatarUrl') or char_data.get('data', {}).get('image')
        
        if not image_url:
            # No image, save JSON only
            json_path = self.download_folder / f"{char_name}_{char_id}.json"
            with open(json_path, 'w', encoding='utf-8') as f:
                json.dump(char_data, f, indent=2, ensure_ascii=False)
            self.log(f"✅ {char_name}: Saved JSON only (no image)")
            return
        
        # Download image
        image_ext = Path(image_url.split('?')[0]).suffix or '.png'
        png_path = self.download_folder / f"{char_name}_{char_id}{image_ext}"
        
        success, message = await self._extract_png_with_json_async(image_url, char_data, png_path)
        
        if success:
            self.log(f"✅ {char_name}: {message}")
        else:
            self.log(f"❌ {char_name}: {message}")
    
    async def run_downloads(self, urls):
        """Run all downloads asynchronously"""
        self.download_btn.config(state='disabled')
        self.progress_bar.start()
        
        async with aiohttp.ClientSession() as session:
            tasks = [self.download_character(session, url) for url in urls if url.strip()]
            await asyncio.gather(*tasks)
        
        self.progress_bar.stop()
        self.download_btn.config(state='normal')
        self.progress_var.set("Download complete!")
        self.log("─" * 40)
        self.log("All downloads finished!")
    
    def start_download(self):
        """Start the download process"""
        urls = self.url_text.get(1.0, tk.END).strip().split('\n')
        urls = [u.strip() for u in urls if u.strip()]
        
        if not urls:
            messagebox.showwarning("Warning", "Please enter at least one URL")
            return
        
        # Ensure download folder exists
        self.download_folder.mkdir(parents=True, exist_ok=True)
        
        self.progress_var.set(f"Downloading {len(urls)} character(s)...")
        self.log(f"Starting download of {len(urls)} character(s)...")
        self.log("─" * 40)
        
        # Run async downloads
        asyncio.run(self.run_downloads(urls))


def main():
    root = tk.Tk()
    app = JanitorAIDownloader(root)
    root.mainloop()


if __name__ == "__main__":
    main()
