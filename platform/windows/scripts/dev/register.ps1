#requires -Version 7.3
# Register only this user's Dev application. Windows owns the default choice.
[CmdletBinding()]
param([switch]$Preview)

$ErrorActionPreference = 'Stop'
$name = 'PlainOpenPDF Dev'
$appId = 'PlainTextOffice.PlainOpenPDF.Dev'
$programId = 'PlainOpenPDF.Dev.Document'
$filename = 'plain-open-pdf-dev.exe'
$program = Join-Path ([Environment]::GetFolderPath('LocalApplicationData')) "Plain Text Office\$name"
$executable = Join-Path $program $filename
$shortcut = Join-Path ([Environment]::GetFolderPath('Programs')) "$name.lnk"
$open = '"{0}" "%1"' -f $executable
$icon = '"{0}",0' -f $executable
$description = 'Read and edit PDFs with the local development build of PlainOpenPDF.'
$classes = 'Software\Classes'
$capabilities = "Software\Plain Text Office\$name\Capabilities"
$entries = [ordered]@{}
foreach ($handler in @("$classes\$programId", "$classes\Applications\$filename")) {
    $entries[$handler] = @{ AppUserModelID = $appId; FriendlyAppName = $name }
    $entries["$handler\DefaultIcon"] = @{ '' = $icon }
    $entries["$handler\shell\open"] = @{ FriendlyAppName = $name }
    $entries["$handler\shell\open\command"] = @{ '' = $open }
}
$entries["$classes\$programId"][''] = 'PDF Document'
$entries["$classes\$programId\Application"] = @{
    ApplicationName = $name; ApplicationIcon = $icon; ApplicationDescription = $description
}
$entries["$classes\Applications\$filename\SupportedTypes"] = @{ '.pdf' = '' }
$entries["$classes\.pdf\OpenWithProgids"] = @{ $programId = '' }
$entries[$capabilities] = @{
    ApplicationName = $name; ApplicationIcon = $icon; ApplicationDescription = $description
}
$entries["$capabilities\FileAssociations"] = @{ '.pdf' = $programId }
$entries['Software\RegisteredApplications'] = @{ $name = $capabilities }
if ($Preview) {
    return [pscustomobject]@{ Executable = $executable; Shortcut = $shortcut; Registry = $entries }
}
if (-not (Test-Path -LiteralPath $executable -PathType Leaf)) { throw "Missing $executable" }

# Guard against replacing a different app or an unrelated Start menu link.
$user = [Microsoft.Win32.Registry]::CurrentUser
foreach ($path in @("$classes\$programId", "$classes\Applications\$filename")) {
    $key = $user.OpenSubKey("$path\shell\open\command")
    if ($key) {
        try {
            if ($key.GetValue('') -ne $open) { throw "Conflicting command at $path." }
        } finally { $key.Dispose() }
    }
}
$registered = [Microsoft.Win32.Registry]::GetValue('HKEY_CURRENT_USER\Software\RegisteredApplications', $name, $null)
if ($registered -and $registered -ne $capabilities) { throw "Conflicting registration for $name." }
$shell = New-Object -ComObject WScript.Shell
$link = $shell.CreateShortcut($shortcut)
if ((Test-Path -LiteralPath $shortcut) -and ($link.TargetPath -ne $executable -or $link.Arguments)) {
    throw "Another shortcut uses $shortcut."
}

# WScript.Shell creates the link, but only the Shell property store can give
# the pinned shortcut the same taskbar identity as the running process.
if (-not ('PlainOpenPdfDev.Shell' -as [type])) {
    Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
namespace PlainOpenPdfDev {
    public static class Shell {
        [StructLayout(LayoutKind.Sequential, Pack=4)]
        struct PropertyKey { public Guid format; public uint id; }
        [StructLayout(LayoutKind.Explicit, Size=24)]
        struct PropVariant {
            [FieldOffset(0)] public ushort type;
            [FieldOffset(8)] public IntPtr value;
        }
        [ComImport, InterfaceType(ComInterfaceType.InterfaceIsIUnknown),
         Guid("886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99")]
        interface IPropertyStore {
            void GetCount(out uint count);
            void GetAt(uint index, out PropertyKey key);
            void GetValue(ref PropertyKey key, out PropVariant value);
            void SetValue(ref PropertyKey key, ref PropVariant value);
            void Commit();
        }
        [DllImport("shell32.dll", CharSet=CharSet.Unicode, ExactSpelling=true, PreserveSig=false)]
        static extern void SHGetPropertyStoreFromParsingName(string path, IntPtr context,
            uint flags, ref Guid iid, [MarshalAs(UnmanagedType.Interface)] out IPropertyStore store);
        [DllImport("shell32.dll")]
        public static extern void SHChangeNotify(int change, uint flags, IntPtr first, IntPtr second);
        public static void SetAppId(string path, string id) {
            var key = new PropertyKey { format = new Guid("9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3"), id = 5 };
            var iid = typeof(IPropertyStore).GUID;
            IPropertyStore store;
            SHGetPropertyStoreFromParsingName(path, IntPtr.Zero, 2, ref iid, out store);
            var value = new PropVariant { type = 31, value = Marshal.StringToCoTaskMemUni(id) };
            try {
                store.SetValue(ref key, ref value);
                store.Commit();
            } finally {
                Marshal.FreeCoTaskMem(value.value);
                Marshal.ReleaseComObject(store);
            }
        }
    }
}
'@
}
$link.TargetPath = $executable
$link.WorkingDirectory = $program
$link.IconLocation = "$executable,0"
$link.Description = $description
$link.Save()
[PlainOpenPdfDev.Shell]::SetAppId($shortcut, $appId)
foreach ($entry in $entries.GetEnumerator()) {
    $key = $user.CreateSubKey($entry.Key)
    try {
        foreach ($item in $entry.Value.GetEnumerator()) {
            $key.SetValue($item.Key, $item.Value, [Microsoft.Win32.RegistryValueKind]::String)
            if ($key.GetValue($item.Key) -cne $item.Value) { throw "Could not verify $($entry.Key)." }
        }
    } finally { $key.Dispose() }
}
# SHCNE_ASSOCCHANGED refreshes Explorer without opening the Settings app.
[PlainOpenPdfDev.Shell]::SHChangeNotify(0x08000000, 0, [IntPtr]::Zero, [IntPtr]::Zero)
Write-Host "Registered $shortcut and the PDF Open with option for this user."
