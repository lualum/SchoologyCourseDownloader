import os
import re
import sys
import time
import shutil
import requests
from pathlib import Path
from urllib.parse import urlparse
import mimetypes
import html
from dotenv import load_dotenv

load_dotenv()

SCHOOLOGY_DOMAIN = "https://schoology.harker.org"
OUTPUT_DIR = "./schoology_downloads"
REQUEST_DELAY = 0.3
COURSE_FILTER = "AP Biology"  # set to "" to download all courses

COOKIE_STRING = os.environ.get("COOKIE_STRING")
if COOKIE_STRING is None:
    print("Please update COOKIE_STRING in the .env file.")
    sys.exit(1)

API_BASE = f"{SCHOOLOGY_DOMAIN.rstrip('/')}/v1"


def _parse_cookies(cookie_str):
    cookies = {}
    for part in cookie_str.split(";"):
        part = part.strip()
        if "=" in part:
            name, _, value = part.partition("=")
            cookies[name.strip()] = value.strip()
    return cookies


def flatten_directory(root_directory):
    """Move single files out of lone subdirectories and remove the empty folders."""
    for root, dirs, files in os.walk(root_directory, topdown=False):
        if len(files) == 1 and len(dirs) == 0:
            file_name = files[0]
            source_path = os.path.join(root, file_name)
            parent_dir = os.path.dirname(root)
            dest_path = os.path.join(parent_dir, file_name)

            if os.path.exists(dest_path):
                base, extension = os.path.splitext(file_name)
                counter = 1
                while os.path.exists(
                    os.path.join(parent_dir, f"{base}_{counter}{extension}")
                ):
                    counter += 1
                dest_path = os.path.join(parent_dir, f"{base}_{counter}{extension}")

            shutil.move(source_path, dest_path)
            os.rmdir(root)


class SchoologyDownloader:
    def __init__(self):
        self.session = requests.Session()
        self.session.headers.update(
            {
                "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/124.0.0.0 Safari/537.36",
                "Accept": "application/json, text/plain, */*",
            }
        )
        domain = urlparse(SCHOOLOGY_DOMAIN).netloc
        for name, value in _parse_cookies(COOKIE_STRING).items():
            self.session.cookies.set(name, value, domain=domain)
        self.output_root = Path(OUTPUT_DIR)
        self.output_root.mkdir(parents=True, exist_ok=True)
        self._downloaded = 0
        self._skipped = 0
        self._errors = 0

    def _get(self, path, params=None):
        url = f"{API_BASE}/{path.lstrip('/')}"
        p = {**(params or {}), "format": "json"}
        time.sleep(REQUEST_DELAY)
        resp = self.session.get(url, params=p)
        if "login" in resp.url or "microsoftonline" in resp.url:
            raise SystemExit(
                f"\nRedirected to login — refresh your cookies.\n({resp.url})"
            )
        if resp.status_code == 401:
            raise SystemExit("\n401 Unauthorized — refresh your cookies.")
        resp.raise_for_status()
        return resp.json()

    def _get_all(self, path, key, extra_params=None):
        """Page through all results for an endpoint."""
        items, start = [], 0
        while True:
            p = {**(extra_params or {}), "start": start, "limit": 200}
            data = self._get(path, p)
            batch = data.get(key) or []
            if isinstance(batch, dict):
                batch = list(batch.values())
            items.extend(batch)
            total = int(data.get("total", len(items)))
            start += len(batch)
            if not batch or start >= total:
                break
        return items

    @staticmethod
    def _safe_name(name):
        name = html.unescape(name)
        return re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip(". ")[:200]

    def _download_file(self, url, dest_dir, filename=None):
        if not url:
            return
        try:
            time.sleep(REQUEST_DELAY)
            resp = self.session.get(url, stream=True, timeout=60, allow_redirects=True)
            resp.raise_for_status()

            if not filename:
                cd = resp.headers.get("Content-Disposition", "")
                m = re.search(
                    r'filename\*?=(?:UTF-8\'\')?["\']?([^"\';\r\n]+)', cd, re.I
                )
                filename = (
                    m.group(1).strip() if m else Path(urlparse(url).path).name or "file"
                )

            filename = self._safe_name(filename)
            if not Path(filename).suffix:
                ext = (
                    mimetypes.guess_extension(
                        (resp.headers.get("Content-Type", "").split(";")[0]).strip()
                    )
                    or ""
                )
                filename += ext

            dest_dir.mkdir(parents=True, exist_ok=True)
            dest = dest_dir / filename
            if dest.exists():
                self._skipped += 1
                return

            with open(dest, "wb") as f:
                for chunk in resp.iter_content(65536):
                    f.write(chunk)
            print(f"Downloaded {filename}")
            self._downloaded += 1
        except Exception as e:
            print(f"Error downloading {url} — {e}")
            self._errors += 1

    def _save_attachments(self, item, dest_dir):
        """Save all files and links attached to a material item."""
        attachments = item.get("attachments") or {}

        files = attachments.get("files", {}) or {}
        file_list = files.get("file") or []
        if isinstance(file_list, dict):
            file_list = [file_list]
        for f in file_list:
            name = f.get("filename") or f.get("title") or "attachment"
            dl = f.get("download_path") or f.get("path") or f.get("url")
            if dl:
                if not dl.startswith("http"):
                    dl = SCHOOLOGY_DOMAIN.rstrip("/") + dl
                dl = dl.replace("api.schoology.harker.org", "schoology.harker.org")
                dl = re.sub(
                    r"schoology\.harker\.org/v1/attachment/",
                    "schoology.harker.org/attachment/",
                    dl,
                )
                self._download_file(dl, dest_dir, name)

        links = attachments.get("links", {}) or {}
        link_list = links.get("link") or []
        if isinstance(link_list, dict):
            link_list = [link_list]
        for link in link_list:
            href = link.get("url", "")
            title = self._safe_name(link.get("title") or href)
            if href:
                dest_dir.mkdir(parents=True, exist_ok=True)
                shortcut = dest_dir / f"{title}.url"
                if not shortcut.exists():
                    shortcut.write_text(f"[InternetShortcut]\nURL={href}\n")
                    print(f"Saved {title}.url")

    def _download_section(self, section_id, dest_root):
        raw = self._get(f"sections/{section_id}/folders/0/materials", {"limit": 200})
        folders = raw.get("folders") or []
        if isinstance(folders, dict):
            folders = list(folders.values())

        folder_info = {str(f["id"]): f for f in folders}

        def folder_path(fid):
            fid = str(fid)
            if fid == "0" or fid not in folder_info:
                return dest_root
            f = folder_info[fid]
            parent = folder_path(str(f.get("parent_id", "0")))
            return parent / self._safe_name(f["title"])

        folder_paths = {fid: folder_path(fid) for fid in folder_info}
        folder_paths["0"] = dest_root

        print(f"  Found {len(folders)} folders")

        docs = self._get_all(f"sections/{section_id}/documents", "document")
        print(f"  {len(docs)} documents — fetching attachments individually...")
        for i, doc in enumerate(docs):
            doc_id = doc["id"]
            title = self._safe_name(doc.get("title") or f"doc_{doc_id}")
            fid = str(doc.get("course_fid") or "0")
            dest = folder_paths.get(fid, dest_root) / title

            if not (doc.get("attachments") or {}).get("files"):
                try:
                    doc = self._get(
                        f"sections/{section_id}/documents/{doc_id}",
                        {"with_attachments": 1},
                    )
                except Exception as e:
                    print(f"Error fetching attachments for {title} — {e}")
                    self._errors += 1
                    continue

            if (i + 1) % 20 == 0:
                print(f"    ... {i+1}/{len(docs)}")

            self._save_attachments(doc, dest)

            body = doc.get("body") or ""
            if body:
                dest.mkdir(parents=True, exist_ok=True)
                out = dest / f"{title}.html"
                if not out.exists():
                    out.write_text(
                        f"<html><body>{body}</body></html>", encoding="utf-8"
                    )
                    print(f"Downloaded {title}.html")

        asgns = self._get_all(f"sections/{section_id}/assignments", "assignment")
        print(f"  {len(asgns)} assignments...")
        for asgn in asgns:
            asgn_id = asgn["id"]
            title = self._safe_name(asgn.get("title") or f"asgn_{asgn_id}")
            fid = str(asgn.get("course_fid") or "0")
            dest = folder_paths.get(fid, dest_root) / title

            if not (asgn.get("attachments") or {}).get("files"):
                try:
                    asgn = self._get(
                        f"sections/{section_id}/assignments/{asgn_id}",
                        {"with_attachments": 1},
                    )
                except Exception as e:
                    print(f"Error fetching attachments for {title} — {e}")
                    self._errors += 1
                    continue

            self._save_attachments(asgn, dest)

        pages = self._get_all(f"sections/{section_id}/pages", "page")
        for page in pages:
            page_id = page["id"]
            title = self._safe_name(page.get("title") or f"page_{page_id}")
            fid = str(page.get("course_fid") or "0")
            dest = folder_paths.get(fid, dest_root) / title
            body = page.get("body") or ""
            if body:
                dest.mkdir(parents=True, exist_ok=True)
                out = dest / f"{title}.html"
                if not out.exists():
                    out.write_text(
                        f"<html><body>{body}</body></html>", encoding="utf-8"
                    )
                    print(f"Downloaded {title}.html")
            self._save_attachments(page, dest)

    def get_my_sections(self):
        me = self._get("users/me")
        uid = me.get("id") or me.get("uid")
        data = self._get(f"users/{uid}/sections")
        secs = data.get("section") or []
        return secs if isinstance(secs, list) else list(secs.values())

    def run(self):
        sections = self.get_my_sections()
        if not sections:
            print("No sections found.")
            return
        for section in sections:
            title = self._safe_name(section.get("course_title", "Course"))
            if COURSE_FILTER and COURSE_FILTER.lower() not in title.lower():
                continue
            sid = section["id"]
            print(f"\n{title}")
            self._download_section(str(sid), self.output_root / title)

        print(
            f"\nDone — {self._downloaded} downloaded, "
            f"{self._skipped} skipped, {self._errors} errors"
        )

        print("\nFlattening lone-file folders...")
        flatten_directory(OUTPUT_DIR)
        print("Flatten complete.")


if __name__ == "__main__":
    SchoologyDownloader().run()
