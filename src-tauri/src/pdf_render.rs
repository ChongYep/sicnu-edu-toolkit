//! Printable HTML purifier (authenticated resource inliner + watermark SVG) and headless Edge PDF renderer.

use crate::cas_pdf::SicnuPdfClient;
use crate::cdp;
use base64::{engine::general_purpose::STANDARD as B64, Engine as _};
use regex::Regex;
use serde_json::json;
use std::path::Path;
use std::time::{Duration, Instant};
use url::Url;

pub const WATERMARK_SVG: &str = r#"<svg xmlns='http://www.w3.org/2000/svg' width='320' height='220'>
<g transform='rotate(-26 160 110)'>
  <text x='160' y='118' text-anchor='middle' font-family='SimSun, Microsoft YaHei, serif'
        font-size='26' font-weight='700' fill='none' stroke='rgba(120,120,120,0.22)'
        stroke-width='1.1' letter-spacing='3'>四川师范大学教务处制</text>
</g></svg>"#;

fn guess_mime(path_or_url: &str) -> &'static str {
    let clean = path_or_url.split('?').next().unwrap_or("").to_lowercase();
    if clean.ends_with(".jpg") || clean.ends_with(".jpeg") {
        "image/jpeg"
    } else if clean.ends_with(".gif") {
        "image/gif"
    } else if clean.ends_with(".svg") {
        "image/svg+xml"
    } else if clean.ends_with(".webp") {
        "image/webp"
    } else {
        "image/png"
    }
}

fn data_uri(raw: &[u8], content_type: &str, url_hint: &str) -> String {
    let mut ct = content_type
        .split(';')
        .next()
        .unwrap_or("")
        .trim()
        .to_lowercase();
    if ct.is_empty() || ct == "application/octet-stream" {
        ct = guess_mime(url_hint).to_string();
    }
    format!("data:{ct};base64,{}", B64.encode(raw))
}

pub async fn prepare_printable_html(
    client: &SicnuPdfClient,
    page_url: &str,
    raw_html: &str,
    add_watermark: bool,
    landscape: bool,
) -> String {
    // 1. Strip script & noscript blocks
    let mut html = Regex::new(r"(?is)<script[\s\S]*?</script>|<noscript[\s\S]*?</noscript>")
        .unwrap()
        .replace_all(raw_html, "")
        .to_string();

    // 2. Replace dynamic page counters tdata="pageNO" / "pageCount"
    html = Regex::new(r#"(?is)(<[^>]*\btdata=["'](?:pageNO|pageCount)["'][^>]*>)[\s\S]*?(</[^>]+>)"#)
        .unwrap()
        .replace_all(&html, "${1}1${2}")
        .to_string();

    // 3. Inline linked stylesheets (+ their url(...) assets)
    let mut inline_styles: Vec<String> = Vec::new();
    let link_re = Regex::new(
        r#"(?is)<link\b[^>]*rel=["'][^"']*stylesheet[^"']*["'][^>]*href=["']([^"']+)["'][^>]*>|<link\b[^>]*href=["']([^"']+)["'][^>]*rel=["'][^"']*stylesheet[^"']*["'][^>]*>"#,
    )
    .unwrap();
    let css_url_re = Regex::new(r#"url\(([^)]+)\)"#).unwrap();

    let links: Vec<(String, String)> = link_re
        .captures_iter(&html)
        .filter_map(|caps| {
            let full = caps[0].to_string();
            let href = caps
                .get(1)
                .or_else(|| caps.get(2))
                .map(|m| m.as_str().to_string())?;
            Some((full, href))
        })
        .collect();

    for (tag, href) in links {
        if let Ok((_ct, css_raw)) = client.fetch_bytes_auth(&href, page_url).await {
            let mut css_text = String::from_utf8_lossy(&css_raw).to_string();
            let css_base = Url::parse(page_url)
                .and_then(|b| b.join(&href))
                .map(|u| u.to_string())
                .unwrap_or_else(|_| page_url.to_string());

            let matches: Vec<(String, String)> = css_url_re
                .captures_iter(&css_text)
                .map(|c| (c[0].to_string(), c[1].trim().trim_matches(&['\'', '"'][..]).to_string()))
                .collect();

            for (orig, inner) in matches {
                if inner.is_empty()
                    || inner.starts_with("data:")
                    || inner.starts_with("http://")
                    || inner.starts_with("https://")
                {
                    continue;
                }
                if let Ok((ict, iraw)) = client.fetch_bytes_auth(&inner, &css_base).await {
                    let rep = format!("url('{}')", data_uri(&iraw, &ict, &inner));
                    css_text = css_text.replace(&orig, &rep);
                }
            }
            inline_styles.push(css_text);
        }
        html = html.replace(&tag, "");
    }

    // 4. Inline <img src="..."> with session cookies
    let img_re = Regex::new(r#"(?is)(<img\b[^>]*\bsrc=["'])([^"']+)(["'])"#).unwrap();
    let imgs: Vec<(String, String)> = img_re
        .captures_iter(&html)
        .map(|c| (c[0].to_string(), c[2].trim().to_string()))
        .collect();
    for (full_prefix, src) in imgs {
        if src.is_empty() || src.starts_with("data:") {
            continue;
        }
        if let Ok((ict, iraw)) = client.fetch_bytes_auth(&src, page_url).await {
            if !iraw.is_empty() {
                let d_uri = data_uri(&iraw, &ict, &src);
                let updated = img_re.replace(&full_prefix, format!("${{1}}{d_uri}${{3}}")).to_string();
                html = html.replacen(&full_prefix, &updated, 1);
            }
        }
    }

    // 5. Build watermark + print A4 CSS + hide toolbars cleanly
    let wm_css = if add_watermark {
        let wm_b64 = B64.encode(WATERMARK_SVG.as_bytes());
        format!(
            r#"
        body::before {{
            content: "";
            position: fixed;
            inset: 0;
            pointer-events: none;
            z-index: 9999;
            background-image: url("data:image/svg+xml;base64,{wm_b64}");
            background-repeat: repeat;
            background-position: center;
        }}"#
        )
    } else {
        String::new()
    };

    let page_orient = if landscape { "A4 landscape" } else { "A4 portrait" };
    let hide_toolbar_css = if html.contains("id=\"divContent\"") || html.contains("id='divContent'") {
        ".div_bg2:not(#divContent .div_bg2), .div_LeftTopButton:not(#divContent .div_LeftTopButton), input[type=\"button\"]:not(#divContent *), input[type=\"submit\"]:not(#divContent *), select:not(#divContent *) { display: none !important; }"
    } else {
        ".div_LeftTopButton, input[type=\"button\"], input[type=\"submit\"] { display: none !important; }"
    };

    let combined_css = format!(
        r#"<style>
{}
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
{hide_toolbar_css}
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
table {{ border-collapse: collapse; }}
thead {{ display: table-header-group; }}
tfoot {{ display: table-footer-group; }}
tr {{ page-break-inside: avoid; }}
{wm_css}
</style>"#,
        inline_styles.join("\n")
    );

    if let Some(pos) = html.to_lowercase().find("</head>") {
        html.insert_str(pos, &combined_css);
    } else {
        html = format!("<!DOCTYPE html><html><head>{combined_css}</head><body>{html}</body></html>");
    }
    html
}

pub async fn render_html_to_pdf(
    html_content: String,
    output_pdf: &Path,
    landscape: bool,
    print_background: bool,
) -> Result<String, String> {
    let out_buf = output_pdf.to_path_buf();
    tokio::task::spawn_blocking(move || {
        if let Some(parent) = out_buf.parent() {
            std::fs::create_dir_all(parent).map_err(|e| format!("创建导出目录失败：{e}"))?;
        }
        let tmp_dir = tempfile::Builder::new()
            .prefix("sicnu_pdf_")
            .tempdir()
            .map_err(|e| format!("创建临时目录失败：{e}"))?;
        let html_path = tmp_dir.path().join("report.html");
        let prof_dir = tmp_dir.path().join("profile");
        std::fs::create_dir_all(&prof_dir).map_err(|e| e.to_string())?;
        std::fs::write(&html_path, html_content).map_err(|e| format!("写入临时 HTML 失败：{e}"))?;

        let file_url = format!("file:///{}", html_path.to_string_lossy().replace('\\', "/"));
        let port = cdp::find_free_port(9265, 9294).ok_or_else(|| "没有可用渲染端口".to_string())?;
        let mut child = cdp::spawn_clean_edge_window(&prof_dir, port, &file_url, true)?;

        let result = (|| -> Result<String, String> {
            let deadline = Instant::now() + Duration::from_secs(20);
            let mut ready = false;
            while Instant::now() < deadline {
                if let Ok(res) = cdp::cdp_call(
                    port,
                    "Runtime.evaluate",
                    json!({"expression": "document.readyState"}),
                    Duration::from_secs(3),
                ) {
                    if res.get("result").and_then(|r| r.get("value")).and_then(|v| v.as_str()) == Some("complete") {
                        ready = true;
                        break;
                    }
                }
                std::thread::sleep(Duration::from_millis(250));
            }
            if !ready {
                return Err("无头渲染引擎启动超时".to_string());
            }
            std::thread::sleep(Duration::from_millis(250));

            let pdf_res = cdp::cdp_call(
                port,
                "Page.printToPDF",
                json!({
                    "landscape": landscape,
                    "displayHeaderFooter": false,
                    "printBackground": print_background,
                    "preferCSSPageSize": true,
                    "paperWidth": 8.27,
                    "paperHeight": 11.69,
                    "marginTop": 0.39,
                    "marginBottom": 0.39,
                    "marginLeft": 0.39,
                    "marginRight": 0.39,
                    "scale": 1.0
                }),
                Duration::from_secs(30),
            )?;
            let b64 = pdf_res
                .get("data")
                .and_then(|v| v.as_str())
                .ok_or_else(|| "PDF 渲染未返回有效数据".to_string())?;
            let bytes = B64.decode(b64).map_err(|e| format!("PDF Base64 解码失败：{e}"))?;
            std::fs::write(&out_buf, bytes).map_err(|e| format!("保存 PDF 失败：{e}"))?;
            Ok(out_buf.to_string_lossy().to_string())
        })();

        cdp::shutdown_edge(&mut child, port);
        drop(tmp_dir);
        result
    })
    .await
    .map_err(|e| e.to_string())?
}

#[cfg(test)]
mod tests {
    use super::*;

    #[tokio::test]
    async fn prepare_html_strips_scripts_and_adds_watermark() {
        let cli = SicnuPdfClient::new();
        let raw = r#"<html><head></head><body><script>alert(1)</script><div class="div_bg2"><input type="button" value="打印"></div><div id="divContent"><p>成绩单</p></div></body></html>"#;
        let out = prepare_printable_html(
            &cli,
            "http://202.115.194.60/ScoreQuery/test.aspx",
            raw,
            true,
            true,
        )
        .await;
        assert!(!out.contains("<script>"));
        assert!(out.contains("A4 landscape"));
        assert!(out.contains("data:image/svg+xml;base64,"));
        assert!(out.contains(".div_bg2:not(#divContent .div_bg2)"));
    }
}
