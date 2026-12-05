"""高保真 HTML 净化、带认证资源内联与 Edge 无头矢量 PDF 渲染引擎。"""
from __future__ import annotations

import base64
import mimetypes
import os
import re
import socket
import subprocess
import tempfile
import time
import urllib.parse

from lxml import html as lxml_html

import sicnu_client as C

WATERMARK_SVG = """<svg xmlns='http://www.w3.org/2000/svg' width='320' height='220'>
<g transform='rotate(-26 160 110)'>
  <text x='160' y='118' text-anchor='middle' font-family='SimSun, Microsoft YaHei, serif'
        font-size='26' font-weight='700' fill='none' stroke='rgba(120,120,120,0.22)'
        stroke-width='1.1' letter-spacing='3'>四川师范大学教务处制</text>
</g></svg>"""


def _data_uri(raw: bytes, content_type: str, url: str) -> str:
    ct = (content_type or "").split(";")[0].strip().lower()
    if not ct or ct == "application/octet-stream":
        ct = mimetypes.guess_type(url.split("?")[0])[0] or "image/png"
    b64 = base64.b64encode(raw).decode("ascii")
    return f"data:{ct};base64,{b64}"


def prepare_printable_html(
    client: C.SicnuClient,
    page_url: str,
    raw_html: str,
    add_watermark: bool = True,
    landscape: bool = False,
) -> str:
    """将教务打印页净化为独立可离线渲染的高保真 A4 HTML（内联全部 CSS 与认证图片）。"""
    doc = lxml_html.fromstring(raw_html)
    for el in list(doc.xpath("//script | //noscript")):
        el.drop_tree()

    has_content_div = bool(doc.xpath("//*[@id='divContent']"))
    if has_content_div:
        for el in list(doc.xpath("//div[contains(@class,'div_bg2')] | //input[@type='button' or @type='submit'] | //select")):
            if not el.xpath("ancestor::*[@id='divContent']"):
                el.drop_tree()
    else:
        for el in list(doc.xpath("//input[@type='button' or @type='submit'] | //div[contains(@class,'div_LeftTopButton')]")):
            el.drop_tree()

    for el in doc.xpath("//*[@tdata='pageNO' or @tdata='pageCount']"):
        el.text = "1"

    inline_styles: list[str] = []
    for link in list(doc.xpath("//link[translate(@rel,'STYLESHEET','stylesheet')='stylesheet' and @href]")):
        href = link.get("href") or ""
        try:
            _ct, css_bytes = client.fetch_bytes(href, referer=page_url)
            css_text = css_bytes.decode("utf-8", "replace")
            css_base = urllib.parse.urljoin(page_url, href)

            def _inline_css_url(m):
                u = m.group(1).strip().strip("'\"")
                if not u or u.startswith(("data:", "http://", "https://")):
                    return m.group(0)
                try:
                    ict, iraw = client.fetch_bytes(u, referer=css_base)
                    return f"url('{_data_uri(iraw, ict, u)}')"
                except Exception:  # noqa: BLE001
                    return f"url('{urllib.parse.urljoin(css_base, u)}')"

            css_text = re.sub(r"url\(([^)]+)\)", _inline_css_url, css_text)
            inline_styles.append(css_text)
        except Exception:  # noqa: BLE001
            pass
        link.drop_tree()

    for img in doc.xpath("//img[@src]"):
        src = (img.get("src") or "").strip()
        if not src or src.startswith("data:"):
            continue
        try:
            ict, iraw = client.fetch_bytes(src, referer=page_url)
            if iraw:
                img.set("src", _data_uri(iraw, ict, src))
        except Exception:  # noqa: BLE001
            img.set("src", urllib.parse.urljoin(page_url, src))

    wm_css = ""
    if add_watermark:
        wm_b64 = base64.b64encode(WATERMARK_SVG.encode("utf-8")).decode("ascii")
        wm_css = f"""
        body::before {{
            content: "";
            position: fixed;
            inset: 0;
            pointer-events: none;
            z-index: 9999;
            background-image: url("data:image/svg+xml;base64,{wm_b64}");
            background-repeat: repeat;
            background-position: center;
        }}
        """

    page_orient = "A4 landscape" if landscape else "A4 portrait"
    override_css = f"""
    @page {{
        size: {page_orient};
        margin: 10mm 10mm 10mm 10mm;
    }}
    html, body {{
        background: #FFFFFF !important;
        margin: 0 !important;
        padding: 0 !important;
        -webkit-print-color-adjust: exact !important;
        print-color-adjust: exact !important;
        font-family: "SimSun", "Microsoft YaHei UI", serif;
    }}
    .PageContainer {{
        background: #FFFFFF !important;
        padding: 0 !important;
        margin: 0 !important;
        border: none !important;
        box-shadow: none !important;
    }}
    .PageStyle, #divContent {{
        background: transparent !important;
        padding: 0 !important;
        margin: 0 auto !important;
        width: 100% !important;
        box-shadow: none !important;
    }}
    table {{
        border-collapse: collapse;
    }}
    thead {{ display: table-header-group; }}
    tfoot {{ display: table-footer-group; }}
    tr {{ page-break-inside: avoid; }}
    {wm_css}
    """

    head = doc.find(".//head")
    if head is None:
        head = lxml_html.Element("head")
        doc.insert(0, head)
    style_el = lxml_html.Element("style")
    style_el.text = "\n".join(inline_styles) + "\n" + override_css
    head.append(style_el)

    return "<!DOCTYPE html>\n" + lxml_html.tostring(doc, encoding="unicode", method="html")


def _port_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.3)
        return s.connect_ex(("127.0.0.1", port)) != 0


def render_html_to_pdf(
    html_content: str,
    output_pdf: str,
    landscape: bool = False,
    print_background: bool = True,
) -> str:
    """使用本机 Microsoft Edge 无头模式 + CDP Page.printToPDF 导出矢量高清 A4 PDF。"""
    edge = C.edge_path()
    if not edge:
        raise RuntimeError("本机未找到 Microsoft Edge，无法生成 PDF")

    os.makedirs(os.path.dirname(os.path.abspath(output_pdf)), exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="sicnu_pdf_") as tmpdir:
        html_path = os.path.join(tmpdir, "report.html")
        profile_dir = os.path.join(tmpdir, "profile")
        with open(html_path, "w", encoding="utf-8") as f:
            f.write(html_content)

        file_url = "file:///" + html_path.replace("\\", "/")
        port = next((p for p in range(9265, 9295) if _port_free(p)), 9265)
        proc = subprocess.Popen(
            [
                edge,
                "--headless=new",
                "--disable-gpu",
                "--no-first-run",
                "--no-default-browser-check",
                f"--user-data-dir={profile_dir}",
                f"--remote-debugging-port={port}",
                file_url,
            ],
            creationflags=0x08000000,
        )
        try:
            deadline = time.time() + 20.0
            ready = False
            while time.time() < deadline:
                try:
                    res = C.cdp_call(port, "Runtime.evaluate", {"expression": "document.readyState"}, timeout=3)
                    if (res.get("result") or {}).get("value") == "complete":
                        ready = True
                        break
                except Exception:  # noqa: BLE001
                    pass
                time.sleep(0.25)
            if not ready:
                raise RuntimeError("无头渲染引擎启动超时")
            time.sleep(0.25)

            pdf_res = C.cdp_call(
                port,
                "Page.printToPDF",
                {
                    "landscape": bool(landscape),
                    "displayHeaderFooter": False,
                    "printBackground": bool(print_background),
                    "preferCSSPageSize": True,
                    "paperWidth": 8.27,
                    "paperHeight": 11.69,
                    "marginTop": 0.39,
                    "marginBottom": 0.39,
                    "marginLeft": 0.39,
                    "marginRight": 0.39,
                    "scale": 1.0,
                },
                timeout=30.0,
            )
            data_b64 = pdf_res.get("data")
            if not data_b64:
                raise RuntimeError("PDF 渲染未返回有效数据")
            with open(output_pdf, "wb") as out:
                out.write(base64.b64decode(data_b64))
            return output_pdf
        finally:
            try:
                C.cdp_call(port, "Browser.close", timeout=2)
            except Exception:  # noqa: BLE001
                pass
            try:
                proc.terminate()
                proc.wait(timeout=3)
            except Exception:  # noqa: BLE001
                try:
                    proc.kill()
                except OSError:
                    pass
