from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path
from typing import Any

from deals.models import Deal

# Keep in sync with app.py / deals_app.py / worker AUMID
APP_ID = "Filip.PirateParadise"


def format_body(deals: list[Deal], max_items: int = 4, cfg: dict[str, Any] | None = None) -> str:
    if not deals:
        return "Žádné hry podle filtrů."
    cfg = cfg or {}
    try:
        max_items = max(1, min(12, int(cfg.get("notify_max_items", max_items) or max_items)))
    except (TypeError, ValueError):
        max_items = 4
    show_store = bool(cfg.get("notify_show_store", True))
    show_price = bool(cfg.get("notify_show_price", True))
    show_disc = bool(cfg.get("notify_show_discount", True))
    lines = []
    for d in deals[:max_items]:
        when = "brzy" if d.timing == "upcoming" else "teď"
        title = d.title
        if d.kind in {"dlc", "bundle"} and d.parent_title:
            title = f"{d.parent_title} → {d.title}"
        head = f"{d.store}: {title}" if show_store else title
        if d.is_free:
            lines.append(f"{head} (zdarma {when})")
            continue
        bits = []
        if show_price:
            bits.append(d.final_label or f"{d.final_minor/100:.0f} {d.currency}")
        if show_disc and d.discount_percent > 0:
            bits.append(f"-{d.discount_percent}%")
        bits.append(when)
        lines.append(f"{head} ({', '.join(bits)})")
    rest = len(deals) - max_items
    if rest > 0:
        lines.append(f"+ ještě {rest}")
    return " | ".join(lines)


def _esc_xml(s: str) -> str:
    return (
        s.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
        .replace("'", "&apos;")
    )


def _ensure_aumid_shortcut() -> None:
    """Action Center needs a Start Menu .lnk with matching AppUserModelID."""
    programs = Path.home() / "AppData" / "Roaming" / "Microsoft" / "Windows" / "Start Menu" / "Programs"
    lnk = programs / "Pirate Paradise.lnk"
    marker = programs / "Pirate Paradise.aumid"
    if marker.exists() and lnk.exists() and marker.read_text(encoding="utf-8").strip() == APP_ID:
        return
    programs.mkdir(parents=True, exist_ok=True)
    root = Path(__file__).resolve().parent.parent
    target = root / "dist" / "Pirate Paradise" / "Pirate Paradise.exe"
    if not target.exists():
        # Point at deals_app via pythonw if available
        py = root / ".venv" / "Scripts" / "pythonw.exe"
        if not py.exists():
            py = root / ".venv" / "Scripts" / "python.exe"
        target_path = str(py if py.exists() else "python")
        args = str(root / "deals_app.py")
    else:
        target_path = str(target)
        args = ""
    work = str(root)
    # Write a small PS1 that creates lnk + sets System.AppUserModel.ID (pid 5)
    ps = r"""
$lnkPath = $env:PP_LNK
$target = $env:PP_TARGET
$args = $env:PP_ARGS
$work = $env:PP_WORK
$appId = $env:PP_APPID
$shell = New-Object -ComObject WScript.Shell
$sc = $shell.CreateShortcut($lnkPath)
$sc.TargetPath = $target
if ($args) { $sc.Arguments = $args }
$sc.WorkingDirectory = $work
$sc.Save()
$sig = @'
using System;
using System.Runtime.InteropServices;
public class PPProp {
  [DllImport("shell32.dll", CharSet=CharSet.Unicode, PreserveSig=false)]
  public static extern void SHGetPropertyStoreFromParsingName(
    string pszPath, IntPtr pbc, uint flags,
    [MarshalAs(UnmanagedType.LPStruct)] Guid riid, out IntPtr ppv);
  [ComImport, Guid("886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
  interface IPropertyStore {
    uint GetCount(out uint cProps);
    uint GetAt(uint iProp, out PropertyKey pkey);
    uint GetValue(ref PropertyKey key, out PropVariant pv);
    uint SetValue(ref PropertyKey key, ref PropVariant pv);
    uint Commit();
  }
  [StructLayout(LayoutKind.Sequential, Pack=4)]
  public struct PropertyKey { public Guid fmtid; public uint pid; }
  [StructLayout(LayoutKind.Sequential)]
  public struct PropVariant {
    public ushort vt; public ushort w1,w2,w3; public IntPtr p; public int p2;
  }
  public static void SetAppId(string path, string appId) {
    IntPtr unk;
    SHGetPropertyStoreFromParsingName(path, IntPtr.Zero, 2 /*GPS_READWRITE*/,
      new Guid("886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99"), out unk);
    var store = (IPropertyStore)Marshal.GetObjectForIUnknown(unk);
    var key = new PropertyKey { fmtid = new Guid("9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3"), pid = 5 };
    var pv = new PropVariant();
    pv.vt = 31; // VT_LPWSTR
    pv.p = Marshal.StringToCoTaskMemUni(appId);
    store.SetValue(ref key, ref pv);
    store.Commit();
    Marshal.FreeCoTaskMem(pv.p);
  }
}
'@
Add-Type -TypeDefinition $sig -ErrorAction SilentlyContinue
try { [PPProp]::SetAppId($lnkPath, $appId) } catch {}
"""
    script = Path(tempfile.gettempdir()) / "pp_aumid_lnk.ps1"
    script.write_text(ps, encoding="utf-8")
    env = {
        **dict(**{k: v for k, v in __import__("os").environ.items()}),
        "PP_LNK": str(lnk),
        "PP_TARGET": target_path,
        "PP_ARGS": args,
        "PP_WORK": work,
        "PP_APPID": APP_ID,
    }
    subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-WindowStyle", "Hidden", "-File", str(script)],
        check=False,
        capture_output=True,
        env=env,
    )
    marker.write_text(APP_ID, encoding="utf-8")


def show_toast(title: str, body: str) -> None:
    title = (title or "Pirate Paradise")[:120]
    body = (body or "")[:400]
    try:
        _ensure_aumid_shortcut()
    except Exception:
        pass

    xml = (
        "<toast duration=\"long\"><visual><binding template=\"ToastGeneric\">"
        f"<text>{_esc_xml(title)}</text><text>{_esc_xml(body)}</text>"
        "</binding></visual></toast>"
    )
    xml_path = Path(tempfile.gettempdir()) / "pp_deals_toast.xml"
    xml_path.write_text(xml, encoding="utf-8")

    # Toast via WinRT; on failure use tray balloon (still lands in notification area)
    ps = f"""
$ErrorActionPreference = 'Continue'
$ok = $false
try {{
  $null = [Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime]
  $null = [Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime]
  $doc = New-Object Windows.Data.Xml.Dom.XmlDocument
  $doc.LoadXml([System.IO.File]::ReadAllText('{str(xml_path).replace("'", "''")}'))
  $toast = [Windows.UI.Notifications.ToastNotification]::new($doc)
  [Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier('{APP_ID}').Show($toast)
  $ok = $true
}} catch {{ $ok = $false }}
if (-not $ok) {{
  Add-Type -AssemblyName System.Windows.Forms
  Add-Type -AssemblyName System.Drawing
  $ni = New-Object System.Windows.Forms.NotifyIcon
  $ni.Icon = [System.Drawing.SystemIcons]::Information
  $ni.Visible = $true
  $ni.BalloonTipTitle = [System.IO.File]::ReadAllText('{str(xml_path).replace("'", "''")}')  # unused placeholder
}}
"""
    # Cleaner balloon fallback without parsing XML in PS:
    title_file = Path(tempfile.gettempdir()) / "pp_toast_title.txt"
    body_file = Path(tempfile.gettempdir()) / "pp_toast_body.txt"
    title_file.write_text(title, encoding="utf-8")
    body_file.write_text(body, encoding="utf-8")
    ps = f"""
$ErrorActionPreference = 'Continue'
$title = [System.IO.File]::ReadAllText('{str(title_file).replace("'", "''")}')
$body = [System.IO.File]::ReadAllText('{str(body_file).replace("'", "''")}')
$xmlPath = '{str(xml_path).replace("'", "''")}'
$ok = $false
try {{
  $null = [Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime]
  $null = [Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime]
  $doc = New-Object Windows.Data.Xml.Dom.XmlDocument
  $doc.LoadXml([System.IO.File]::ReadAllText($xmlPath))
  $toast = [Windows.UI.Notifications.ToastNotification]::new($doc)
  [Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier('{APP_ID}').Show($toast)
  $ok = $true
}} catch {{ $ok = $false }}
if (-not $ok) {{
  Add-Type -AssemblyName System.Windows.Forms
  Add-Type -AssemblyName System.Drawing
  $ni = New-Object System.Windows.Forms.NotifyIcon
  $ni.Icon = [System.Drawing.SystemIcons]::Information
  $ni.Visible = $true
  $ni.ShowBalloonTip(10000, $title, $body, [System.Windows.Forms.ToolTipIcon]::Info)
  Start-Sleep -Seconds 8
  $ni.Dispose()
}}
"""
    script = Path(tempfile.gettempdir()) / "pp_deals_toast.ps1"
    script.write_text(ps, encoding="utf-8")
    subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-WindowStyle", "Hidden", "-File", str(script)],
        check=False,
        capture_output=True,
    )
