import ipaddress
import json
import socket
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from tools.errors import ToolError
from tools.tool import Tool


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(
        self,
        req: Any,
        fp: Any,
        code: int,
        msg: str,
        headers: Any,
        newurl: str,
    ) -> None:
        return None


def _validate_public_url(url: str) -> urllib.parse.ParseResult:
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ToolError("Only http:// and https:// URLs are allowed")
    if parsed.username or parsed.password:
        raise ToolError("Credentials in URL are not allowed")

    host = parsed.hostname.lower().rstrip(".")
    if (
        host == "localhost"
        or host.endswith(".localhost")
        or host.endswith(".internal")
        or host == "metadata.google.internal"
    ):
        raise ToolError(f"Private hostname is not allowed: {host}")

    try:
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (ValueError, socket.gaierror) as e:
        raise ToolError(f"Invalid or unresolvable URL host: {e}")

    for info in infos:
        address = str(info[4][0])
        try:
            ip = ipaddress.ip_address(address)
        except ValueError:
            raise ToolError(f"Invalid resolved address: {address}")
        if (
            ip.is_private
            or ip.is_loopback
            or ip.is_link_local
            or ip.is_reserved
            or ip.is_multicast
            or ip.is_unspecified
        ):
            raise ToolError(f"Private or reserved address is not allowed: {address}")

    return parsed


class WebFetchTool(Tool):
    name = "web_fetch"
    description = (
        "Fetch the content of a URL and return it as text/markdown. "
        "Useful for reading documentation, API responses, or web pages."
    )

    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "url": {
                    "type": "string",
                    "description": "The URL to fetch content from.",
                },
                "timeout": {
                    "type": "integer",
                    "description": "Request timeout in seconds (default 30).",
                },
            },
            "required": ["url"],
        }

    def execute(self, **kwargs: Any) -> dict[str, Any]:
        url: str = kwargs["url"]
        timeout: int = kwargs.get("timeout", 30)

        if not url.startswith(("http://", "https://")):
            url = "https://" + url

        _validate_public_url(url)

        try:
            req = urllib.request.Request(
                url,
                headers={
                    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Nex/1.0",
                },
            )
            opener = urllib.request.build_opener(_NoRedirect)
            with opener.open(req, timeout=timeout) as response:
                content_type = response.headers.get("Content-Type", "")
                raw = response.read()

                if response.status in (301, 302, 303, 307, 308):
                    return {
                        "success": False,
                        "error": "Redirects are not allowed",
                        "url": url,
                    }

                if "application/json" in content_type:
                    data = json.loads(raw)
                    text = json.dumps(data, indent=2, ensure_ascii=False)
                else:
                    text = raw.decode("utf-8", errors="replace")

                return {
                    "success": True,
                    "content": text,
                    "url": url,
                    "status": response.status,
                    "content_type": content_type,
                }

        except urllib.error.HTTPError as e:
            return {
                "success": False,
                "error": f"HTTP {e.code}: {e.reason}",
                "url": url,
            }
        except urllib.error.URLError as e:
            return {
                "success": False,
                "error": f"URL error: {e.reason}",
                "url": url,
            }
        except ValueError as e:
            raise ToolError(f"Invalid URL: {e}")
        except Exception as e:
            raise ToolError(f"Failed to fetch URL: {e}")


class WebSearchTool(Tool):
    name = "web_search"
    description = (
        "Search the internet for information. Returns relevant results with titles, "
        "snippets, and URLs. Requires SERPAPI_KEY or SEARCHAPI_KEY configured."
    )

    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "The search query.",
                },
                "max_results": {
                    "type": "integer",
                    "description": "Maximum number of results to return (default 8).",
                },
            },
            "required": ["query"],
        }

    def execute(self, **kwargs: Any) -> dict[str, Any]:
        query: str = kwargs["query"]
        max_results: int = kwargs.get("max_results", 8)

        import os
        api_key = os.getenv("SERPAPI_KEY") or os.getenv("SEARCHAPI_KEY") or ""

        if api_key:
            return self._search_with_api(query, max_results, api_key)

        return self._search_fallback(query, max_results)

    def _search_with_api(self, query: str, max_results: int, api_key: str) -> dict[str, Any]:
        import urllib.parse
        params = urllib.parse.urlencode({
            "q": query,
            "num": min(max_results, 10),
            "api_key": api_key,
        })
        url = f"https://serpapi.com/search?{params}"

        try:
            req = urllib.request.Request(url)
            with urllib.request.urlopen(req, timeout=15) as response:
                data = json.loads(response.read().decode())
                results = []
                for item in data.get("organic_results", [])[:max_results]:
                    results.append({
                        "title": item.get("title", ""),
                        "url": item.get("link", ""),
                        "snippet": item.get("snippet", ""),
                    })
                return {"success": True, "results": results, "query": query}
        except Exception:
            return self._search_fallback(query, max_results)

    def _search_fallback(self, query: str, max_results: int) -> dict[str, Any]:
        import urllib.parse
        encoded = urllib.parse.quote(query)
        url = f"https://html.duckduckgo.com/html/?q={encoded}"

        try:
            req = urllib.request.Request(
                url,
                headers={
                    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Nex/1.0",
                },
            )
            with urllib.request.urlopen(req, timeout=15) as response:
                html = response.read().decode("utf-8", errors="replace")

                import re
                results = []
                for match in re.finditer(
                    r'<a rel="nofollow" class="result__a" href="([^"]+)".*?>(.*?)</a>.*?'
                    r'<a class="result__snippet"[^>]*>(.*?)</a>',
                    html,
                    re.DOTALL,
                ):
                    results.append({
                        "url": match.group(1),
                        "title": re.sub(r"<[^>]+>", "", match.group(2)).strip(),
                        "snippet": re.sub(r"<[^>]+>", "", match.group(3)).strip(),
                    })
                    if len(results) >= max_results:
                        break

                return {"success": True, "results": results, "query": query}

        except Exception as e:
            return {
                "success": False,
                "error": f"Web search unavailable: {e}",
                "query": query,
            }
