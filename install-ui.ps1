# install-ui.ps1 - the progress window of INSTALL.bat (it is started by INSTALL.bat; do not run it by hand).
#
# It never installs anything. INSTALL.bat writes the state of the six steps into <Dir>\state.txt and
# install-helpers.ps1 writes the running download into <Dir>\dl.txt; this window only reads them and draws them.
# Questions and "Cancel" travel back through <Dir>\answer.txt and <Dir>\cancel.txt.
#
# Preview the window with fake data (nothing is installed):
#   powershell -NoProfile -ExecutionPolicy Bypass -Sta -File install-ui.ps1 -Demo
#
# Keep this file plain ASCII: Windows PowerShell 5.1 reads a file without a BOM as ANSI and would garble other characters.
param(
    [string]$Dir,
    [string]$Log,
    [switch]$Demo
)
$ErrorActionPreference = 'Stop'

# WPF needs a single-threaded apartment
if ([Threading.Thread]::CurrentThread.GetApartmentState() -ne 'STA') {
    $again = @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-Sta', '-WindowStyle', 'Hidden', '-File', ('"' + $PSCommandPath + '"'))
    if ($Dir) { $again += @('-Dir', ('"' + $Dir + '"')) }
    if ($Log) { $again += @('-Log', ('"' + $Log + '"')) }
    if ($Demo) { $again += '-Demo' }
    Start-Process -FilePath 'powershell.exe' -ArgumentList $again | Out-Null
    exit 0
}

function Write-UiLog([string]$m) {
    if (-not $Log) { return }
    try { Add-Content -LiteralPath $Log -Value ('[' + (Get-Date -Format 'yyyy-MM-dd HH:mm:ss') + '] progress window: ' + $m) } catch { }
}

try {
    Add-Type -AssemblyName PresentationFramework, PresentationCore, WindowsBase
} catch {
    Write-UiLog ('WPF is not available: ' + $_.Exception.Message)
    exit 1
}

if (-not $Dir) {
    $Dir = Join-Path ([IO.Path]::GetTempPath()) 'windlp-ui-demo'
}
if (-not (Test-Path -LiteralPath $Dir)) { New-Item -ItemType Directory -Path $Dir -Force | Out-Null }

# ---------------------------------------------------------------------------------------------------------
# look (the app's Cyberpunk theme)
# ---------------------------------------------------------------------------------------------------------
$Pal = @{
    BG = '#0a0a14'; PANEL = '#10101e'; EDGE = '#1f3d4d'; CYAN = '#00f0ff'; MAGENTA = '#ff2bd6'
    GREEN = '#39ff14'; RED = '#ff3860'; YELLOW = '#fcee0a'; TEXT = '#d6f6ff'; MUTED = '#6b7a99'
    TRACK = '#16162b'; DIM = '#3b4560'; SOFTGREEN = '#8fe3a0'; SKIPGREEN = '#2fa36b'; SKIPTEXT = '#6fae8f'
}
$G_OK = [string][char]0x2713
$G_FAIL = [string][char]0x2715
$G_MID = [string][char]0x00B7
$brushConv = New-Object System.Windows.Media.BrushConverter
function Brush([string]$hex) { return $brushConv.ConvertFromString($hex) }

$Steps = @(
    $null,
    @{ n = 'Visual C++ runtime';   d = 'Needed by the video tools' },
    @{ n = 'Python runtime';       d = 'Private copy - your own Python is not touched' },
    @{ n = 'yt-dlp';               d = 'The download engine, latest release' },
    @{ n = 'FFmpeg and FFprobe';   d = 'Merges video and audio, converts to MP3' },
    @{ n = 'Deno';                 d = 'Solves the YouTube challenges' },
    @{ n = 'Final check';          d = 'Starts every tool once to be sure it works' }
)

$xaml = @'
<Window xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation"
        xmlns:x="http://schemas.microsoft.com/winfx/2006/xaml"
        Title="Windows-DLP Setup" Width="880" SizeToContent="Height"
        WindowStyle="None" AllowsTransparency="True" Background="Transparent"
        ResizeMode="CanMinimize" WindowStartupLocation="CenterScreen"
        FontFamily="Consolas" UseLayoutRounding="True">
  <Window.Resources>
    <Style x:Key="Btn" TargetType="Button">
      <Setter Property="Foreground" Value="#d6f6ff"/>
      <Setter Property="Background" Value="#16162b"/>
      <Setter Property="BorderBrush" Value="#2b3a55"/>
      <Setter Property="BorderThickness" Value="1"/>
      <Setter Property="Padding" Value="18,8"/>
      <Setter Property="Margin" Value="8,0,0,0"/>
      <Setter Property="FontFamily" Value="Consolas"/>
      <Setter Property="FontSize" Value="13"/>
      <Setter Property="Cursor" Value="Hand"/>
      <Setter Property="Template">
        <Setter.Value>
          <ControlTemplate TargetType="Button">
            <Border x:Name="bd" Background="{TemplateBinding Background}" BorderBrush="{TemplateBinding BorderBrush}"
                    BorderThickness="{TemplateBinding BorderThickness}" CornerRadius="8" Padding="{TemplateBinding Padding}">
              <ContentPresenter HorizontalAlignment="Center" VerticalAlignment="Center"/>
            </Border>
            <ControlTemplate.Triggers>
              <Trigger Property="IsMouseOver" Value="True"><Setter TargetName="bd" Property="BorderBrush" Value="#00f0ff"/></Trigger>
              <Trigger Property="IsEnabled" Value="False"><Setter Property="Opacity" Value="0.4"/></Trigger>
            </ControlTemplate.Triggers>
          </ControlTemplate>
        </Setter.Value>
      </Setter>
    </Style>
    <Style x:Key="BtnPrimary" TargetType="Button" BasedOn="{StaticResource Btn}">
      <Setter Property="Background" Value="#00f0ff"/>
      <Setter Property="Foreground" Value="#05050a"/>
      <Setter Property="BorderBrush" Value="#00f0ff"/>
      <Setter Property="FontWeight" Value="Bold"/>
    </Style>
    <Style x:Key="IconBtn" TargetType="Button">
      <Setter Property="Foreground" Value="#6b7a99"/>
      <Setter Property="Background" Value="Transparent"/>
      <Setter Property="FontSize" Value="14"/>
      <Setter Property="Cursor" Value="Hand"/>
      <Setter Property="Template">
        <Setter.Value>
          <ControlTemplate TargetType="Button">
            <Border x:Name="bd" Width="34" Height="30" CornerRadius="8" Background="{TemplateBinding Background}">
              <ContentPresenter HorizontalAlignment="Center" VerticalAlignment="Center"/>
            </Border>
            <ControlTemplate.Triggers>
              <Trigger Property="IsMouseOver" Value="True">
                <Setter TargetName="bd" Property="Background" Value="#1a1a3a"/>
                <Setter Property="Foreground" Value="#d6f6ff"/>
              </Trigger>
            </ControlTemplate.Triggers>
          </ControlTemplate>
        </Setter.Value>
      </Setter>
    </Style>
    <Style x:Key="LinkBtn" TargetType="Button">
      <Setter Property="Foreground" Value="#6b7a99"/>
      <Setter Property="Background" Value="Transparent"/>
      <Setter Property="FontSize" Value="12"/>
      <Setter Property="Cursor" Value="Hand"/>
      <Setter Property="Template">
        <Setter.Value>
          <ControlTemplate TargetType="Button">
            <ContentPresenter HorizontalAlignment="Left" VerticalAlignment="Center"/>
            <ControlTemplate.Triggers>
              <Trigger Property="IsMouseOver" Value="True"><Setter Property="Foreground" Value="#00f0ff"/></Trigger>
            </ControlTemplate.Triggers>
          </ControlTemplate>
        </Setter.Value>
      </Setter>
    </Style>
  </Window.Resources>

  <Grid Margin="18">
    <Border CornerRadius="16" Background="#0a0a14" BorderBrush="#1f3d4d" BorderThickness="1">
      <Border.Effect>
        <DropShadowEffect BlurRadius="26" ShadowDepth="0" Opacity="0.30" Color="#00f0ff"/>
      </Border.Effect>
      <Grid>
        <Grid.RowDefinitions>
          <RowDefinition Height="Auto"/>
          <RowDefinition Height="Auto"/>
          <RowDefinition Height="Auto"/>
          <RowDefinition Height="Auto"/>
          <RowDefinition Height="Auto"/>
        </Grid.RowDefinitions>

        <!-- header -->
        <Grid x:Name="Header" Grid.Row="0" Background="Transparent" Margin="24,20,14,8">
          <Grid.ColumnDefinitions>
            <ColumnDefinition Width="Auto"/>
            <ColumnDefinition Width="*"/>
            <ColumnDefinition Width="Auto"/>
          </Grid.ColumnDefinitions>
          <Image x:Name="Logo" Width="42" Height="42" VerticalAlignment="Center"/>
          <StackPanel Grid.Column="1" Margin="14,0,0,0" VerticalAlignment="Center">
            <TextBlock Text="WINDOWS-DLP" FontSize="20" FontWeight="Bold" Foreground="#00f0ff"/>
            <TextBlock x:Name="Tagline" Text="Setup" FontSize="12" Foreground="#6b7a99" Margin="0,2,0,0"/>
          </StackPanel>
          <StackPanel Grid.Column="2" Orientation="Horizontal" VerticalAlignment="Top">
            <Button x:Name="MinBtn" Style="{StaticResource IconBtn}" Content="_" ToolTip="Minimize"/>
            <Button x:Name="XBtn" Style="{StaticResource IconBtn}" Content="X" ToolTip="Close"/>
          </StackPanel>
        </Grid>

        <!-- overall progress -->
        <Grid Grid.Row="1" Margin="24,8,24,16">
          <Grid.RowDefinitions>
            <RowDefinition Height="Auto"/>
            <RowDefinition Height="Auto"/>
            <RowDefinition Height="Auto"/>
          </Grid.RowDefinitions>
          <Grid.ColumnDefinitions>
            <ColumnDefinition Width="*"/>
            <ColumnDefinition Width="Auto"/>
          </Grid.ColumnDefinitions>
          <TextBlock x:Name="Headline" Text="Getting ready" FontSize="19" FontWeight="Bold" Foreground="#d6f6ff" TextTrimming="CharacterEllipsis"/>
          <TextBlock x:Name="Percent" Grid.Column="1" Text="0%" FontSize="19" FontWeight="Bold" Foreground="#00f0ff"/>
          <TextBlock x:Name="SubLine" Grid.Row="1" Grid.ColumnSpan="2" Text="" FontSize="12" Foreground="#6b7a99" Margin="0,3,0,10"/>
          <Border x:Name="OverallTrack" Grid.Row="2" Grid.ColumnSpan="2" Height="8" CornerRadius="4" Background="#16162b" ClipToBounds="True">
            <Border x:Name="OverallFill" Width="0" HorizontalAlignment="Left" CornerRadius="4">
              <Border.Background>
                <LinearGradientBrush StartPoint="0,0" EndPoint="1,0">
                  <GradientStop Color="#00f0ff" Offset="0"/>
                  <GradientStop Color="#ff2bd6" Offset="1"/>
                </LinearGradientBrush>
              </Border.Background>
            </Border>
          </Border>
        </Grid>

        <!-- steps + activity -->
        <Grid Grid.Row="2" Margin="24,0,24,0">
          <Grid.ColumnDefinitions>
            <ColumnDefinition Width="330"/>
            <ColumnDefinition Width="16"/>
            <ColumnDefinition Width="*"/>
          </Grid.ColumnDefinitions>
          <StackPanel x:Name="StepsPanel" Grid.Column="0"/>

          <Grid Grid.Column="2">
            <Border x:Name="ActivityCard" Background="#10101e" BorderBrush="#1f3d4d" BorderThickness="1" CornerRadius="12" Padding="22" Margin="0,0,0,8">
              <StackPanel VerticalAlignment="Center">
                <TextBlock x:Name="ActPill" Text="WORKING" FontSize="11" FontWeight="Bold" Foreground="#00f0ff"/>
                <TextBlock x:Name="ActLabel" Text="" FontSize="18" FontWeight="Bold" Foreground="#d6f6ff" TextWrapping="Wrap" Margin="0,6,0,0"/>
                <TextBlock x:Name="ActNote" Text="" FontSize="12" Foreground="#6b7a99" TextWrapping="Wrap" Margin="0,4,0,0"/>
                <Border x:Name="ActTrack" Height="14" CornerRadius="7" Background="#16162b" ClipToBounds="True" Margin="0,22,0,0">
                  <Border x:Name="ActFill" Width="0" HorizontalAlignment="Left" CornerRadius="7">
                    <Border.Background>
                      <LinearGradientBrush StartPoint="0,0" EndPoint="1,0">
                        <GradientStop Color="#00f0ff" Offset="0"/>
                        <GradientStop Color="#7b6cff" Offset="1"/>
                      </LinearGradientBrush>
                    </Border.Background>
                  </Border>
                </Border>
                <Grid Margin="0,10,0,0">
                  <TextBlock x:Name="ActBytes" Text="" FontSize="13" Foreground="#d6f6ff" HorizontalAlignment="Left"/>
                  <TextBlock x:Name="ActSpeed" Text="" FontSize="13" Foreground="#00f0ff" HorizontalAlignment="Right"/>
                </Grid>
                <TextBlock x:Name="ActHost" Text="" FontSize="11" Foreground="#6b7a99" Margin="0,8,0,0"/>
              </StackPanel>
            </Border>

            <Border x:Name="ResultCard" Visibility="Collapsed" Background="#10101e" BorderBrush="#1f3d4d" BorderThickness="1" CornerRadius="12" Padding="24" Margin="0,0,0,8">
              <StackPanel VerticalAlignment="Center" HorizontalAlignment="Center">
                <TextBlock x:Name="ResIcon" Text="" FontSize="56" FontWeight="Bold" HorizontalAlignment="Center" Foreground="#39ff14"/>
                <TextBlock x:Name="ResTitle" Text="" FontSize="20" FontWeight="Bold" Foreground="#d6f6ff" HorizontalAlignment="Center" TextAlignment="Center" TextWrapping="Wrap" Margin="0,6,0,0"/>
                <TextBlock x:Name="ResText" Text="" FontSize="13" Foreground="#a9bdd6" HorizontalAlignment="Center" TextAlignment="Center" TextWrapping="Wrap" Margin="0,10,0,0" MaxWidth="400"/>
              </StackPanel>
            </Border>
          </Grid>
        </Grid>

        <!-- details -->
        <Border x:Name="DetailsBox" Grid.Row="3" Visibility="Collapsed" Margin="24,6,24,0" Background="#05050a" BorderBrush="#1b2030" BorderThickness="1" CornerRadius="10">
          <TextBox x:Name="LogBox" IsReadOnly="True" Height="150" Background="Transparent" BorderThickness="0" Foreground="#9fb3c8"
                   FontSize="11" TextWrapping="Wrap" VerticalScrollBarVisibility="Auto" Padding="10"/>
        </Border>

        <!-- footer -->
        <Grid Grid.Row="4" Margin="24,12,24,20">
          <Grid.ColumnDefinitions>
            <ColumnDefinition Width="*"/>
            <ColumnDefinition Width="Auto"/>
          </Grid.ColumnDefinitions>
          <StackPanel Orientation="Vertical" VerticalAlignment="Center">
            <StackPanel Orientation="Horizontal">
              <Button x:Name="DetailsBtn" Style="{StaticResource LinkBtn}" Content="Show details"/>
              <Button x:Name="TermBtn" Style="{StaticResource LinkBtn}" Content="See terminal log" Margin="18,0,0,0" Visibility="Collapsed"/>
            </StackPanel>
            <TextBlock x:Name="FootHint" Text="" FontSize="11" Foreground="#6b7a99" Margin="0,4,0,0" TextWrapping="Wrap" MaxWidth="520"/>
          </StackPanel>
          <StackPanel Grid.Column="1" Orientation="Horizontal" VerticalAlignment="Center">
            <Button x:Name="OpenLogBtn" Style="{StaticResource Btn}" Content="Open log" Visibility="Collapsed"/>
            <Button x:Name="CancelBtn" Style="{StaticResource Btn}" Content="Cancel"/>
            <Button x:Name="CloseBtn" Style="{StaticResource BtnPrimary}" Content="Close" Visibility="Collapsed"/>
          </StackPanel>
        </Grid>

        <!-- question overlay -->
        <Border x:Name="AskOverlay" Grid.RowSpan="5" Visibility="Collapsed" CornerRadius="16" Background="#E605050A">
          <Border Width="560" Background="#10101e" BorderBrush="#00f0ff" BorderThickness="1" CornerRadius="14" Padding="26"
                  VerticalAlignment="Center" HorizontalAlignment="Center">
            <StackPanel>
              <TextBlock x:Name="AskTitle" Text="" FontSize="17" FontWeight="Bold" Foreground="#00f0ff" TextWrapping="Wrap"/>
              <TextBlock x:Name="AskText" Text="" FontSize="13" Foreground="#d6f6ff" TextWrapping="Wrap" Margin="0,12,0,22"/>
              <StackPanel Orientation="Horizontal" HorizontalAlignment="Right">
                <Button x:Name="AskBtn1" Style="{StaticResource Btn}" Content=""/>
                <Button x:Name="AskBtn2" Style="{StaticResource Btn}" Content=""/>
                <Button x:Name="AskBtn3" Style="{StaticResource Btn}" Content="" Visibility="Collapsed"/>
              </StackPanel>
            </StackPanel>
          </Border>
        </Border>
      </Grid>
    </Border>
  </Grid>
</Window>
'@

$rowXaml = @'
<Border xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation"
        xmlns:x="http://schemas.microsoft.com/winfx/2006/xaml"
        Margin="0,0,0,8" Padding="12,9" CornerRadius="10" Background="#10101e" BorderBrush="#1b2030" BorderThickness="1">
  <Grid>
    <Grid.ColumnDefinitions>
      <ColumnDefinition Width="40"/>
      <ColumnDefinition Width="*"/>
    </Grid.ColumnDefinitions>
    <Grid x:Name="Ico" Width="26" Height="26" HorizontalAlignment="Left" VerticalAlignment="Center">
      <Ellipse x:Name="Ring" Stroke="#3b4560" StrokeThickness="2" Fill="Transparent"/>
      <TextBlock x:Name="Glyph" HorizontalAlignment="Center" VerticalAlignment="Center" FontSize="13" FontWeight="Bold" Foreground="#3b4560"/>
    </Grid>
    <StackPanel Grid.Column="1" VerticalAlignment="Center">
      <TextBlock x:Name="Name" FontSize="14" FontWeight="SemiBold" Foreground="#d6f6ff"/>
      <TextBlock x:Name="Sub" FontSize="11" Foreground="#6b7a99" TextTrimming="CharacterEllipsis" Margin="0,2,0,0"/>
    </StackPanel>
  </Grid>
</Border>
'@

# ---------------------------------------------------------------------------------------------------------
# small helpers
# ---------------------------------------------------------------------------------------------------------
$oem = [Text.Encoding]::GetEncoding([Globalization.CultureInfo]::CurrentCulture.TextInfo.OEMCodePage)

function ToInt($v) {
    $r = [int64]0
    if ([int64]::TryParse([string]$v, [ref]$r)) { return $r }
    return [int64]0
}

function Read-AllText([string]$path, $encoding) {
    $fs = $null
    $sr = $null
    try {
        $share = [IO.FileShare]::ReadWrite -bor [IO.FileShare]::Delete
        $fs = New-Object IO.FileStream($path, [IO.FileMode]::Open, [IO.FileAccess]::Read, $share)
        $sr = New-Object IO.StreamReader($fs, $encoding)
        return $sr.ReadToEnd()
    } catch {
        return $null
    } finally {
        if ($sr) { $sr.Dispose() } elseif ($fs) { $fs.Dispose() }
    }
}

# key=value lines -> hashtable ($null when the file is missing, empty or being written)
function Read-Kv([string]$path, $encoding) {
    if (-not (Test-Path -LiteralPath $path)) { return $null }
    $txt = Read-AllText $path $encoding
    if (-not $txt) { return $null }
    $h = @{}
    foreach ($line in ($txt -split "`r?`n")) {
        $i = $line.IndexOf('=')
        if ($i -gt 0) { $h[$line.Substring(0, $i)] = $line.Substring($i + 1) }
    }
    if ($h.Count -eq 0) { return $null }
    return $h
}

function Format-Size([int64]$b) {
    if ($b -ge 1GB) { return ('{0:N2} GB' -f ($b / 1GB)) }
    if ($b -ge 1MB) { return ('{0:N1} MB' -f ($b / 1MB)) }
    if ($b -ge 1KB) { return ('{0:N0} KB' -f ($b / 1KB)) }
    return ([string]$b + ' B')
}

function Format-Eta([double]$sec) {
    if ($sec -lt 2) { return 'a moment left' }
    if ($sec -ge 3600) { return ('about ' + [int][Math]::Floor($sec / 3600) + ' h ' + [int][Math]::Floor(($sec % 3600) / 60) + ' min left') }
    if ($sec -ge 60) { return ('about ' + [int][Math]::Floor($sec / 60) + ' min ' + [int]($sec % 60) + ' s left') }
    return ('about ' + [int]$sec + ' s left')
}

function Write-Atomic([string]$name, [string]$text) {
    try {
        $p = Join-Path $Dir $name
        $tmp = $p + '.new'
        [IO.File]::WriteAllText($tmp, $text)
        Move-Item -LiteralPath $tmp -Destination $p -Force
    } catch { }
}

# ---------------------------------------------------------------------------------------------------------
# window
# ---------------------------------------------------------------------------------------------------------
try {
    $win = [System.Windows.Markup.XamlReader]::Parse($xaml)
} catch {
    Write-UiLog ('window could not be built: ' + $_.Exception.Message)
    exit 1
}

$ui = @{}
foreach ($n in @('Header', 'Tagline', 'MinBtn', 'XBtn', 'Headline', 'Percent', 'SubLine', 'OverallTrack', 'OverallFill',
        'StepsPanel', 'ActivityCard', 'ActPill', 'ActLabel', 'ActNote', 'ActTrack', 'ActFill', 'ActBytes', 'ActSpeed', 'ActHost',
        'ResultCard', 'ResIcon', 'ResTitle', 'ResText', 'DetailsBox', 'LogBox', 'DetailsBtn', 'FootHint',
        'OpenLogBtn', 'CancelBtn', 'CloseBtn', 'AskOverlay', 'AskTitle', 'AskText', 'AskBtn1', 'AskBtn2',
        'AskBtn3', 'TermBtn', 'Logo')) {
    $ui[$n] = $win.FindName($n)
    if (-not $ui[$n]) { Write-UiLog ('window part missing: ' + $n); exit 1 }
}
$styleBtn = $win.Resources['Btn']
$stylePrimary = $win.Resources['BtnPrimary']

# one mutable bag for everything the timers and buttons share
$Bag = @{
    phase = 'run'; cur = 1; stopping = $false; canClose = $false; askKind = ''
    overallShown = 0.0; overallTarget = 0.0; actShown = 0.0; actTarget = -1.0; marquee = 0.0
    logPos = -1; started = Get-Date; rows = @($null); logLines = 0; lastErr = ''
}

$ui.MinBtn.Content = [string][char]0x2013
$ui.XBtn.Content = $G_FAIL
$ui.Tagline.Text = 'SETUP  ' + $G_MID + '  getting your downloader ready'

for ($i = 1; $i -le 6; $i++) {
    $el = [System.Windows.Markup.XamlReader]::Parse($rowXaml)
    $row = @{
        el = $el; ico = $el.FindName('Ico'); ring = $el.FindName('Ring'); glyph = $el.FindName('Glyph')
        name = $el.FindName('Name'); sub = $el.FindName('Sub'); num = $i; desc = $Steps[$i].d; status = ''; text = '~'
    }
    $row.name.Text = $Steps[$i].n
    [void]$ui.StepsPanel.Children.Add($el)
    $Bag.rows += , $row
}

function New-Pulse {
    $d = New-Object System.Windows.Duration -ArgumentList ([TimeSpan]::FromMilliseconds(750))
    $a = New-Object System.Windows.Media.Animation.DoubleAnimation -ArgumentList 0.35, 1.0, $d
    $a.AutoReverse = $true
    $a.RepeatBehavior = [System.Windows.Media.Animation.RepeatBehavior]::Forever
    return $a
}

function Set-Row($row, [string]$status, [string]$text) {
    if ($row.status -eq $status -and $row.text -eq $text) { return }
    $row.status = $status
    $row.text = $text
    $col = $Pal.DIM; $glyph = [string]$row.num; $subCol = $Pal.MUTED; $edge = '#1b2030'; $nameCol = $Pal.MUTED
    switch ($status) {
        'run'  { $col = $Pal.CYAN;       $subCol = $Pal.CYAN;       $edge = '#0e6f78'; $nameCol = $Pal.TEXT }
        'ok'   { $col = $Pal.GREEN;      $glyph = $G_OK;   $subCol = $Pal.SOFTGREEN; $nameCol = $Pal.TEXT }
        'skip' { $col = $Pal.SKIPGREEN;  $glyph = $G_OK;   $subCol = $Pal.SKIPTEXT;  $nameCol = $Pal.TEXT }
        'warn' { $col = $Pal.YELLOW;     $glyph = '!';     $subCol = $Pal.YELLOW;    $nameCol = $Pal.TEXT }
        'fail' { $col = $Pal.RED;        $glyph = $G_FAIL; $subCol = $Pal.RED;       $edge = '#6b1f2e'; $nameCol = $Pal.TEXT }
    }
    $row.ring.Stroke = Brush $col
    $row.glyph.Foreground = Brush $col
    $row.glyph.Text = $glyph
    $row.name.Foreground = Brush $nameCol
    $row.el.BorderBrush = Brush $edge
    $shown = $row.desc
    if ($text) { $shown = $text }
    $row.sub.Text = $shown
    $row.sub.Foreground = Brush $subCol
    $row.ico.BeginAnimation([System.Windows.UIElement]::OpacityProperty, $null)
    $row.ico.Opacity = 1.0
    if ($status -eq 'run') {
        $row.ico.BeginAnimation([System.Windows.UIElement]::OpacityProperty, (New-Pulse))
    }
}

# ---------------------------------------------------------------------------------------------------------
# the installer's terminal: hidden by INSTALL.bat, popped out on request. It writes its window handle to console.txt.
# ---------------------------------------------------------------------------------------------------------
try {
    Add-Type -Namespace WinDlp -Name Term -MemberDefinition @'
[DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr h, int cmd);
[DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr h);
'@
} catch { Write-UiLog ('terminal switching is not available: ' + $_.Exception.Message) }

function Get-TerminalHandle {
    $p = Join-Path $Dir 'console.txt'
    if (-not (Test-Path -LiteralPath $p)) { return [IntPtr]::Zero }
    return [IntPtr](ToInt ([string](Read-AllText $p ([Text.Encoding]::ASCII))).Trim())
}

function Set-Terminal([bool]$show) {
    try {
        $h = Get-TerminalHandle
        if ($h -eq [IntPtr]::Zero) { return $false }
        [void][WinDlp.Term]::ShowWindow($h, $(if ($show) { 9 } else { 0 }))
        if ($show) { [void][WinDlp.Term]::SetForegroundWindow($h) }
        return $true
    } catch { return $false }
}

try {
    $art = Join-Path $PSScriptRoot 'assets\arc-reactor.png'
    if (Test-Path -LiteralPath $art) {
        $img = New-Object System.Windows.Media.Imaging.BitmapImage -ArgumentList (New-Object Uri -ArgumentList $art)
        $ui.Logo.Source = $img
        $win.Icon = $img
    }
} catch { Write-UiLog ('icon not loaded: ' + $_.Exception.Message) }

# ---------------------------------------------------------------------------------------------------------
# questions from INSTALL.bat, and the confirmation for Cancel
# ---------------------------------------------------------------------------------------------------------
function Show-Ask([string]$kind, [string]$title, [string]$text, [string]$b1, [string]$b2, [int]$primary, [string]$b3 = '') {
    $Bag.askKind = $kind
    $ui.AskTitle.Text = $title
    $ui.AskText.Text = $text
    $ui.AskBtn1.Content = $b1
    $ui.AskBtn2.Content = $b2
    if ($primary -eq 1) { $ui.AskBtn1.Style = $stylePrimary; $ui.AskBtn2.Style = $styleBtn }
    else { $ui.AskBtn1.Style = $styleBtn; $ui.AskBtn2.Style = $stylePrimary }
    $ui.AskBtn3.Content = $b3
    $ui.AskBtn3.Visibility = $(if ($b3) { 'Visible' } else { 'Collapsed' })
    $ui.AskBtn3.Style = $styleBtn
    if ($b3) { $ui.AskBtn1.Style = $stylePrimary; $ui.AskBtn2.Style = $styleBtn }
    $Bag.askLast = $(if ($b3) { 3 } else { 2 })
    $ui.AskOverlay.Visibility = 'Visible'
}

function Hide-Ask { $ui.AskOverlay.Visibility = 'Collapsed'; $Bag.askKind = '' }

function Send-Answer([int]$i) {
    $kind = $Bag.askKind
    Hide-Ask
    if ($kind -eq 'bat') {
        Write-Atomic 'answer.txt' ([string]$i)
    } elseif ($kind -eq 'cancel' -and $i -eq 2) {
        $Bag.stopping = $true
        if (-not $Demo) { Write-Atomic 'cancel.txt' 'x' }
        $ui.CancelBtn.IsEnabled = $false
        $ui.FootHint.Text = 'Stopping after the current step - a download in progress is dropped at once.'
        if ($Demo) { $Bag.canClose = $true; $win.Close() }
    }
}

function Request-Cancel {
    if ($Bag.stopping -or $Bag.askKind -eq 'bat') { return }
    if ($Bag.phase -in @('done', 'error', 'cancelled', 'exit')) { $Bag.canClose = $true; $win.Close(); return }
    Show-Ask 'cancel' 'Stop the installation?' 'Anything that already works is kept, and half-finished downloads are thrown away. You can run INSTALL.bat again at any time.' 'Keep installing' 'Stop' 1
}

# ---------------------------------------------------------------------------------------------------------
# demo data (-Demo): the same shape of data INSTALL.bat writes, driven by a clock
# ---------------------------------------------------------------------------------------------------------
function Get-DemoState {
    $t = ((Get-Date) - $Bag.started).TotalSeconds
    $st = @{ cur = 1; phase = 'run'; err = ''; stop = ''; steps = @($null) }
    $dl = $null
    for ($i = 1; $i -le 6; $i++) { $st.steps += , @('wait', '') }
    $plan = @(
        @(0.0, 1.4, 1, 'Checking', 'skip', 'Already installed'),
        @(1.4, 3.6, 2, 'Installing - this can take a minute', 'ok', 'Python 3.12.10 installed'),
        @(3.6, 8.0, 3, 'Downloading latest release', 'ok', 'Updated to the latest version'),
        @(8.0, 17.0, 4, 'Downloading', 'ok', 'Installed'),
        @(17.0, 21.5, 5, 'Downloading', 'ok', 'Installed'),
        @(21.5, 24.0, 6, 'Testing every tool', 'ok', 'All tools work')
    )
    foreach ($p in $plan) {
        $idx = [int]$p[2]
        if ($t -ge $p[1]) { $st.steps[$idx] = @($p[4], $p[5]); continue }
        if ($t -ge $p[0]) {
            $st.cur = $idx
            $st.steps[$idx] = @('run', $p[3])
            $frac = ($t - $p[0]) / ($p[1] - $p[0])
            if ($idx -eq 3) { $dl = @{ phase = 'download'; label = 'yt-dlp (latest, updated by the app itself afterwards)'; bytes = [int64](18.5MB * $frac); total = [int64]18.5MB; speed = 3.4MB; note = 'Source 1 of 1 - attempt 1 of 3'; host = 'github.com' } }
            if ($idx -eq 4) {
                if ($frac -lt 0.88) { $dl = @{ phase = 'download'; label = 'FFmpeg + FFprobe'; bytes = [int64](96MB * ($frac / 0.88)); total = [int64]96MB; speed = 11.8MB; note = 'Source 1 of 3 - attempt 1 of 3'; host = 'github.com' } }
                else { $dl = @{ phase = 'verify'; label = 'FFmpeg + FFprobe'; bytes = [int64]96MB; total = [int64]96MB; speed = 0; note = 'Checking the file and its SHA-256'; host = 'github.com' } }
            }
            if ($idx -eq 5) { $dl = @{ phase = 'download'; label = 'Deno (JavaScript runtime for YouTube challenges)'; bytes = [int64](38MB * $frac); total = [int64]38MB; speed = 9.2MB; note = 'Source 1 of 1 - attempt 1 of 3'; host = 'github.com' } }
            break
        }
    }
    if ($t -ge 24.0) { $st.phase = 'done'; $st.cur = 6 }
    if ($t -ge 29.0) { $st.phase = 'exit' }
    return @{ st = $st; dl = $dl }
}

# ---------------------------------------------------------------------------------------------------------
# read the real state
# ---------------------------------------------------------------------------------------------------------
function Read-State {
    if ($Demo) { return Get-DemoState }
    $kv = Read-Kv (Join-Path $Dir 'state.txt') $oem
    if (-not $kv) { return $null }
    $st = @{ cur = 1; phase = 'run'; err = ''; stop = ''; steps = @($null) }
    $curv = [int](ToInt $kv['cur'])
    if ($curv -ge 1 -and $curv -le 6) { $st.cur = $curv }
    if ($kv['phase']) { $st.phase = [string]$kv['phase'] }
    if ($kv['err']) { $st.err = [string]$kv['err'] }
    if ($kv['stop']) { $st.stop = [string]$kv['stop'] }
    for ($i = 1; $i -le 6; $i++) {
        $v = [string]$kv['s' + $i]
        $status = 'wait'; $text = ''
        if ($v) {
            $k = $v.IndexOf('#')
            if ($k -ge 0) { $status = $v.Substring(0, $k); $text = $v.Substring($k + 1) } else { $status = $v }
        }
        $st.steps += , @($status, $text)
    }
    $dl = $null
    $d = Read-Kv (Join-Path $Dir 'dl.txt') ([Text.Encoding]::UTF8)
    if ($d -and $d['phase'] -and $d['phase'] -ne 'idle') {
        $dl = @{ phase = [string]$d['phase']; label = [string]$d['label']; bytes = (ToInt $d['bytes']); total = (ToInt $d['total'])
                 speed = [double](ToInt $d['speed']); note = [string]$d['note']; host = [string]$d['host'] }
    }
    return @{ st = $st; dl = $dl }
}

function Update-Log {
    if (-not $Log -or $Demo) { return }
    if (-not (Test-Path -LiteralPath $Log)) { return }
    $fs = $null
    try {
        $share = [IO.FileShare]::ReadWrite -bor [IO.FileShare]::Delete
        $fs = New-Object IO.FileStream($Log, [IO.FileMode]::Open, [IO.FileAccess]::Read, $share)
        $len = $fs.Length
        if ($Bag.logPos -lt 0) { $Bag.logPos = [Math]::Max([int64]0, $len - 3000) }
        if ($len -lt $Bag.logPos) { $Bag.logPos = 0 }
        if ($len -eq $Bag.logPos) { return }
        [void]$fs.Seek($Bag.logPos, [IO.SeekOrigin]::Begin)
        $buf = New-Object byte[] ([int]($len - $Bag.logPos))
        $n = $fs.Read($buf, 0, $buf.Length)
        $last = -1
        for ($k = $n - 1; $k -ge 0; $k--) { if ($buf[$k] -eq 10) { $last = $k; break } }
        if ($last -lt 0) { return }
        $Bag.logPos = $Bag.logPos + $last + 1
        $chunk = [Text.Encoding]::UTF8.GetString($buf, 0, $last + 1)
        $sb = New-Object Text.StringBuilder
        foreach ($line in ($chunk -split "`r?`n")) {
            if (-not $line.Trim()) { continue }
            $clean = [regex]::Replace($line, '^\[[^\]]*\]\s*(helper:\s*|progress window:\s*)?', '')
            if ($clean.Trim()) { [void]$sb.AppendLine($clean.TrimEnd()) }
        }
        if ($sb.Length -gt 0) {
            $ui.LogBox.AppendText($sb.ToString())
            if ($ui.LogBox.Text.Length -gt 40000) { $ui.LogBox.Text = $ui.LogBox.Text.Substring(20000) }
            $ui.LogBox.ScrollToEnd()
        }
    } catch {
    } finally {
        if ($fs) { $fs.Dispose() }
    }
}

# ---------------------------------------------------------------------------------------------------------
# draw one snapshot
# ---------------------------------------------------------------------------------------------------------
function Update-Ui($st, $dl) {
    $phase = [string]$st.phase
    $Bag.phase = $phase
    $cur = [int]$st.cur
    $stepName = $Steps[$cur].n

    for ($i = 1; $i -le 6; $i++) {
        Set-Row $Bag.rows[$i] $st.steps[$i][0] $st.steps[$i][1]
    }

    # overall progress
    $sum = 0.0
    for ($i = 1; $i -le 6; $i++) {
        $stat = $st.steps[$i][0]
        if ($stat -in @('ok', 'skip', 'warn', 'fail')) { $sum += 1.0 }
        elseif ($stat -eq 'run') {
            $part = 0.35
            if ($dl -and $dl.phase -eq 'download' -and $dl.total -gt 0) { $part = 0.08 + 0.82 * ([Math]::Min(1.0, $dl.bytes / [double]$dl.total)) }
            elseif ($dl -and $dl.phase -eq 'verify') { $part = 0.92 }
            $sum += $part
        }
    }
    $frac = $sum / 6.0
    if ($phase -eq 'done' -or $phase -eq 'exit') { $frac = 1.0 }
    $Bag.overallTarget = $frac
    $ui.Percent.Text = ([string][int][Math]::Floor($frac * 100)) + '%'

    # activity card and result card
    $showResult = $phase -in @('done', 'error', 'cancelled', 'exit')
    $ui.ActivityCard.Visibility = $(if ($showResult) { 'Collapsed' } else { 'Visible' })
    $ui.ResultCard.Visibility = $(if ($showResult) { 'Visible' } else { 'Collapsed' })

    $runText = ''
    if ($st.steps[$cur][0] -eq 'run') { $runText = [string]$st.steps[$cur][1] }

    if ($dl -and $dl.phase -eq 'download') {
        $ui.ActPill.Text = 'DOWNLOADING'
        $ui.ActPill.Foreground = Brush $Pal.CYAN
        $ui.ActLabel.Text = $dl.label
        $ui.ActNote.Text = $dl.note
        if ($dl.total -gt 0) {
            $Bag.actTarget = [Math]::Min(1.0, $dl.bytes / [double]$dl.total)
            $ui.ActBytes.Text = (Format-Size $dl.bytes) + ' of ' + (Format-Size $dl.total)
        } else {
            $Bag.actTarget = -1.0
            $ui.ActBytes.Text = (Format-Size $dl.bytes) + ' downloaded'
        }
        $speedText = ''
        if ($dl.speed -gt 1) {
            $speedText = (Format-Size ([int64]$dl.speed)) + '/s'
            if ($dl.total -gt 0 -and $dl.bytes -lt $dl.total) { $speedText += '  ' + $G_MID + '  ' + (Format-Eta (($dl.total - $dl.bytes) / $dl.speed)) }
        }
        $ui.ActSpeed.Text = $speedText
        $ui.ActHost.Text = $(if ($dl.host) { 'from ' + $dl.host } else { '' })
        $ui.Headline.Text = 'Downloading ' + $stepName
    } elseif ($dl -and $dl.phase -eq 'verify') {
        $ui.ActPill.Text = 'VERIFYING'
        $ui.ActPill.Foreground = Brush $Pal.MAGENTA
        $ui.ActLabel.Text = $dl.label
        $ui.ActNote.Text = $dl.note
        $Bag.actTarget = 1.0
        $ui.ActBytes.Text = Format-Size $dl.bytes
        $ui.ActSpeed.Text = ''
        $ui.ActHost.Text = $(if ($dl.host) { 'from ' + $dl.host } else { '' })
        $ui.Headline.Text = 'Verifying ' + $stepName
    } else {
        $ui.ActPill.Text = 'WORKING'
        $ui.ActPill.Foreground = Brush $Pal.CYAN
        $ui.ActLabel.Text = $stepName
        $ui.ActNote.Text = $(if ($runText) { $runText } else { $Steps[$cur].d })
        $Bag.actTarget = -1.0
        $ui.ActBytes.Text = ''
        $ui.ActSpeed.Text = ''
        $ui.ActHost.Text = ''
        $ui.Headline.Text = $(if ($runText) { $stepName + ' ' + $G_MID + ' ' + $runText } else { 'Working on ' + $stepName })
    }
    $ui.SubLine.Text = 'Step ' + $cur + ' of 6'

    # footer and result wording per phase
    $ui.OpenLogBtn.Visibility = 'Collapsed'
    $ui.CloseBtn.Visibility = 'Collapsed'
    $ui.CancelBtn.Visibility = 'Visible'
    if ($phase -eq 'run' -or $phase -eq 'ask') {
        if (-not $Bag.stopping) { $ui.FootHint.Text = 'You can keep using your PC. This window closes by itself when everything is ready.' }
    }
    if ($phase -eq 'ask') { $ui.Headline.Text = 'Waiting for your decision' }
    if ($showResult) {
        $ui.CancelBtn.Visibility = 'Collapsed'
        $ui.CloseBtn.Visibility = 'Visible'
        if ($phase -eq 'done' -or $phase -eq 'exit') {
            $ui.Headline.Text = 'Everything is installed'
            $ui.SubLine.Text = 'yt-dlp, FFmpeg, FFprobe, Deno and Python all start correctly'
            $ui.ResIcon.Text = $G_OK
            $ui.ResIcon.Foreground = Brush $Pal.GREEN
            $ui.ResTitle.Text = 'You are all set'
            $ui.ResText.Text = 'Windows-DLP is starting now. Run INSTALL.bat again at any time to repair or update.'
            $ui.FootHint.Text = 'This window closes in a moment.'
        } elseif ($phase -eq 'cancelled') {
            $ui.Headline.Text = 'Setup was cancelled'
            $ui.SubLine.Text = 'Nothing broken was left behind'
            $ui.ResIcon.Text = '-'
            $ui.ResIcon.Foreground = Brush $Pal.YELLOW
            $ui.ResTitle.Text = 'Cancelled'
            $ui.ResText.Text = [string]$st.err
            $ui.FootHint.Text = 'Run INSTALL.bat again whenever you like - everything that already works is kept.'
        } else {
            $ui.Headline.Text = 'Setup stopped'
            $ui.SubLine.Text = $(if ($st.stop) { 'Stopped at step ' + $st.stop } else { 'Something went wrong' })
            $ui.ResIcon.Text = $G_FAIL
            $ui.ResIcon.Foreground = Brush $Pal.RED
            $ui.ResTitle.Text = 'This step could not finish'
            $ui.ResText.Text = [string]$st.err
            $ui.FootHint.Text = 'A detailed record was saved to install-log.txt next to INSTALL.bat.'
            if ($Log) { $ui.OpenLogBtn.Visibility = 'Visible' }
        }
    }

    # question from INSTALL.bat
    if ($phase -eq 'ask') {
        if ($Bag.askKind -ne 'bat') {
            $lines = Read-AllText (Join-Path $Dir 'ask.txt') $oem
            if ($lines) {
                $parts = @($lines -split "`r?`n")
                if ($parts.Count -ge 3) {
                    $third = ''
                    if ($parts.Count -ge 4) { $third = $parts[3] }
                    Show-Ask 'bat' 'Your decision is needed' $parts[0] $parts[1] $parts[2] 2 $third
                }
            }
        }
    } elseif ($Bag.askKind -eq 'bat') {
        Hide-Ask
    }
}

function Tick {
    try {
        $snap = Read-State
        if ($ui.TermBtn.Visibility -ne 'Visible' -and (Get-TerminalHandle) -ne [IntPtr]::Zero) { $ui.TermBtn.Visibility = 'Visible' }
        if ($snap) { Update-Ui $snap.st $snap.dl }
        $Bag.ticks = 1 + [int]$Bag.ticks
        if (($Bag.ticks % 3) -eq 0) { Update-Log }
        if ($Bag.phase -eq 'exit') { $Bag.canClose = $true; $win.Close() }
    } catch {
        $Bag.lastErr = $_.Exception.Message
    }
}

function Animate {
    try {
        $trackW = $ui.OverallTrack.ActualWidth
        $Bag.overallShown = $Bag.overallShown + (($Bag.overallTarget - $Bag.overallShown) * 0.12)
        $ui.OverallFill.Width = [Math]::Max(0.0, $trackW * $Bag.overallShown)

        $aw = $ui.ActTrack.ActualWidth
        if ($Bag.actTarget -ge 0) {
            $Bag.actShown = $Bag.actShown + (($Bag.actTarget - $Bag.actShown) * 0.2)
            $ui.ActFill.Margin = New-Object System.Windows.Thickness -ArgumentList 0, 0, 0, 0
            $ui.ActFill.Width = [Math]::Max(0.0, $aw * $Bag.actShown)
        } else {
            $Bag.marquee = $Bag.marquee + 0.06
            $w = $aw * 0.3
            $x = ($aw - $w) * (0.5 + 0.5 * [Math]::Sin($Bag.marquee))
            $ui.ActFill.Width = $w
            $ui.ActFill.Margin = New-Object System.Windows.Thickness -ArgumentList $x, 0, 0, 0
            $Bag.actShown = 0.0
        }
    } catch { }
}

# ---------------------------------------------------------------------------------------------------------
# events
# ---------------------------------------------------------------------------------------------------------
$ui.Header.Add_MouseLeftButtonDown({ try { $win.DragMove() } catch { } })
$ui.MinBtn.Add_Click({ $win.WindowState = [System.Windows.WindowState]::Minimized })
$ui.XBtn.Add_Click({ Request-Cancel })
$ui.CancelBtn.Add_Click({ Request-Cancel })
$ui.CloseBtn.Add_Click({ $Bag.canClose = $true; $win.Close() })
$ui.AskBtn1.Add_Click({ Send-Answer 1 })
$ui.AskBtn2.Add_Click({ Send-Answer 2 })
$ui.AskBtn3.Add_Click({ Send-Answer 3 })
$ui.TermBtn.Add_Click({
        $show = -not $Bag.termShown
        if (Set-Terminal $show) {
            $Bag.termShown = $show
            $ui.TermBtn.Content = $(if ($show) { 'Hide terminal log' } else { 'See terminal log' })
        }
    })
$ui.DetailsBtn.Add_Click({
        if ($ui.DetailsBox.Visibility -eq 'Visible') {
            $ui.DetailsBox.Visibility = 'Collapsed'
            $ui.DetailsBtn.Content = 'Show details'
        } else {
            $ui.DetailsBox.Visibility = 'Visible'
            $ui.DetailsBtn.Content = 'Hide details'
            Update-Log
        }
    })
$ui.OpenLogBtn.Add_Click({
        try { Start-Process -FilePath 'notepad.exe' -ArgumentList ('"' + $Log + '"') | Out-Null } catch { }
    })

$win.Add_Closing({
        param($sender, $e)
        if ($Bag.canClose) { return }
        if ($Bag.phase -in @('done', 'error', 'cancelled', 'exit')) { return }
        $e.Cancel = $true
        if ($Bag.askKind -eq 'bat') { Send-Answer $Bag.askLast; return }
        Request-Cancel
    })

$win.Add_ContentRendered({
        try {
            $win.Topmost = $true
            [void]$win.Activate()
            $win.Topmost = $false
        } catch { }
        # INSTALL.bat waits for this file before it hands the screen over to the window
        Write-Atomic 'alive' ([string]$PID)
    })

$timer = New-Object System.Windows.Threading.DispatcherTimer
$timer.Interval = [TimeSpan]::FromMilliseconds(150)
$timer.Add_Tick({ Tick })
$anim = New-Object System.Windows.Threading.DispatcherTimer
$anim.Interval = [TimeSpan]::FromMilliseconds(33)
$anim.Add_Tick({ Animate })

try {
    Tick
    $timer.Start()
    $anim.Start()
    [void]$win.ShowDialog()
} catch {
    Write-UiLog ('stopped: ' + $_.Exception.Message)
} finally {
    $timer.Stop()
    $anim.Stop()
    # closed in the middle of an install: give the person the terminal back
    if ($Bag.phase -notin @('done', 'error', 'cancelled', 'exit')) { [void](Set-Terminal $true) }
    # INSTALL.bat notices that the window is gone when this file disappears
    try { Remove-Item -LiteralPath (Join-Path $Dir 'alive') -Force -ErrorAction SilentlyContinue } catch { }
}
exit 0
