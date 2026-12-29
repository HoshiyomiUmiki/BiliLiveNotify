"""Direct HTTPS pools. Preserve system proxy handling and cookie processing."""
import io
import ssl
import urllib.request
import urllib.error
import urllib.response
from email.message import Message
from urllib.parse import urlsplit
import urllib3

_pool = urllib3.PoolManager(num_pools=8, maxsize=6, ssl_context=ssl.create_default_context())


class PersistentHTTPS(urllib.request.HTTPSHandler):
    def https_open(self, req):
        global failed
        try:
            return self._request(req)
        except (OSError, urllib.error.URLError):
            failed = True
            raise

    def _request(self, req):
        if req.has_proxy() or getattr(req, "_tunnel_host", None):
            return super().https_open(req)
        timeout = req.timeout if isinstance(req.timeout, (float, int)) else 20
        headers = {k: v for k, v in req.header_items() if k.lower() != "connection"}
        try:
            response = _pool.request(req.get_method(), req.full_url, headers=headers,
                                     body=req.data, retries=False, redirect=False,
                                     timeout=urllib3.Timeout(connect=min(6, timeout), read=timeout))
        except urllib3.exceptions.HTTPError as exc:
            raise urllib.error.URLError(str(exc)) from exc
        info = Message()
        for k, v in response.headers.items():
            info[k] = v
        result = urllib.response.addinfourl(io.BytesIO(response.data), info,
                                             req.full_url, response.status)
        result.msg = response.reason
        return result


direct = False
failed = False


def opener(*handlers):
    proxy = urllib.request.ProxyHandler({}) if direct else urllib.request.ProxyHandler()
    return urllib.request.build_opener(proxy, PersistentHTTPS(), *handlers)


def reset(mode):
    global direct, _direct, _standard, failed
    failed = False
    direct = mode == "direct"
    _pool.clear()
    _direct = opener()
    _standard = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def open_other(req, timeout):
    return (_standard.open if direct else urllib.request.urlopen)(req, timeout=timeout)


reset("system")


def open_api(req, timeout):
    host = urlsplit(req.full_url).hostname or ""
    if host not in ("api.live.bilibili.com", "api.bot.qq.com", "bots.qq.com"):
        return open_other(req, timeout)
    return _direct.open(req, timeout=timeout)
