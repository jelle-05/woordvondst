# Tekent de app-iconen (PNG) naar het ontwerp van woordvondst/static/icon.svg.
# Gebruik: powershell -File tools\make_icons.ps1
Add-Type -AssemblyName System.Drawing
$out = Join-Path $PSScriptRoot "..\woordvondst\static\icons"
New-Item -ItemType Directory -Force $out | Out-Null

function New-Icon([int]$size, [string]$name, [bool]$rounded, [double]$scale = 1.0) {
    $bmp = New-Object System.Drawing.Bitmap $size, $size
    $g = [System.Drawing.Graphics]::FromImage($bmp)
    $g.SmoothingMode = [System.Drawing.Drawing2D.SmoothingMode]::AntiAlias
    $g.Clear([System.Drawing.Color]::Transparent)
    $u = $size / 32.0                       # het SVG-ontwerp is 32 x 32
    $bg = New-Object System.Drawing.SolidBrush ([System.Drawing.ColorTranslator]::FromHtml("#FAF7F2"))
    if ($rounded) {
        $r = 8 * $u * 2
        $p = New-Object System.Drawing.Drawing2D.GraphicsPath
        $p.AddArc(0, 0, $r, $r, 180, 90); $p.AddArc($size - $r, 0, $r, $r, 270, 90)
        $p.AddArc($size - $r, $size - $r, $r, $r, 0, 90); $p.AddArc(0, $size - $r, $r, $r, 90, 90)
        $p.CloseFigure(); $g.FillPath($bg, $p)
    } else {
        $g.FillRectangle($bg, 0, 0, $size, $size)
    }
    # Cirkels rond het midden, eventueel kleiner (veilige zone van maskable-iconen)
    $c = $size / 2.0
    $circle = {
        param($cx, $cy, $rad, $color, $alpha)
        $col = [System.Drawing.ColorTranslator]::FromHtml($color)
        $b = New-Object System.Drawing.SolidBrush ([System.Drawing.Color]::FromArgb($alpha, $col))
        $x = $c + ($cx - 16) * $u * $scale; $y = $c + ($cy - 16) * $u * $scale; $rr = $rad * $u * $scale
        $g.FillEllipse($b, [single]($x - $rr), [single]($y - $rr), [single](2 * $rr), [single](2 * $rr))
    }
    & $circle 13 16 6 "#4E7A62" 255
    & $circle 21 16 6 "#4D6F94" ([int](255 * 0.35))
    $bmp.Save((Join-Path $out $name), [System.Drawing.Imaging.ImageFormat]::Png)
    $g.Dispose(); $bmp.Dispose()
}

New-Icon 192 "icon-192.png" $true
New-Icon 512 "icon-512.png" $true
New-Icon 512 "icon-maskable-512.png" $false 0.8
New-Icon 180 "apple-touch-icon.png" $false 0.9
Get-ChildItem $out | ForEach-Object { "$($_.Name) $($_.Length) bytes" }
