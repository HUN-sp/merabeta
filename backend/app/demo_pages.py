"""Tiny web pages the REAL phone's browser opens during the leave-approval demo.

They stand in for the college's approval site. Everything on them is synthetic (Roll No SST-SYN-2026, a
fixed demo OTP). They hold no secrets, take no input that is stored, and are only meant for the home Wi-Fi.
"""
from __future__ import annotations

import html

DEMO_OTP = "482916"  # synthetic demo code; shown on the page the way a real SMS banner would show it

_STYLE = """
*{box-sizing:border-box}body{margin:0;font-family:system-ui,sans-serif;background:#f4f6fb;color:#16192b}
header{background:#1f3a8a;color:#fff;padding:18px 20px;font-size:20px;font-weight:700}
main{padding:22px;display:flex;flex-direction:column;gap:18px}h1{margin:0;font-size:28px}
.card{background:#fff;border:1px solid #d6dbf0;border-radius:18px;padding:18px;font-size:21px;line-height:1.45}
.btn{display:flex;align-items:center;justify-content:center;min-height:84px;border-radius:22px;border:0;
font-size:28px;font-weight:700;text-decoration:none;text-align:center;width:100%}
.ok{background:#1f9d57;color:#fff}.no{background:#fff;color:#2d3250;border:2px solid #8a90ad}
.notice{background:#eef1ff;border-left:8px solid #6366f1;border-radius:14px;padding:14px;font-size:19px}
input{width:100%;height:78px;font-size:36px;text-align:center;letter-spacing:.3em;border:2px solid #8a90ad;border-radius:18px}
small{color:#5b6180}
"""


def _page(title: str, body: str) -> str:
    return (
        "<!doctype html><html lang='en'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        f"<title>{html.escape(title)}</title><style>{_STYLE}</style></head><body>"
        f"<header>SST College (synthetic demo)</header><main>{body}"
        "<small>Prototype page for the MeraBeta demo. Synthetic data only.</small></main></body></html>"
    )


def approval_page() -> str:
    return _page("Parent Leave Approval", """
<h1>Parent Leave Approval</h1>
<div class='card'>Student Roll No SST-SYN-2026 requests leave. Please approve or decline.</div>
<a class='btn ok' href='/leave/otp'>Approve</a>
<a class='btn no' href='/leave/declined'>Decline</a>""")


def otp_page() -> str:
    return _page("Verify OTP", f"""
<h1>Verify OTP</h1>
<div class='notice'>SST-COLLEGE: OTP {DEMO_OTP} for leave approval (synthetic demo code). Never share it.</div>
<input type='text' inputmode='numeric' autocomplete='off' maxlength='6' placeholder='Enter 6-digit OTP' aria-label='Enter 6-digit OTP'>
<a class='btn ok' href='/leave/done'>Verify</a>
<a class='btn no' href='/leave/otp'>Resend OTP</a>""")


def done_page() -> str:
    return _page("Approved", "<h1>Approved</h1><div class='card'>Leave approved. Thank you.</div>")


def declined_page() -> str:
    return _page("Declined", "<h1>Declined</h1><div class='card'>Leave declined.</div>")
