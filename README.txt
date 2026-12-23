WINDOWS-DLP  (version 15.0)
===========================
A friendly Windows front end for yt-dlp: paste links, pick MP3 / MP4 / MKV, download.

FIRST TIME
  1. Extract the WHOLE zip to a normal folder (Desktop, Documents, C:\Windows-DLP).
     Do not run INSTALL.bat from inside the zip preview.
  2. Double-click INSTALL.bat (click "Yes" on the Windows prompt if it appears -
     it only appears when the Visual C++ runtime is missing).
     It downloads and sets up everything inside this folder:
       - Visual C++ runtime (only if missing)
       - Python + tkinter (private copy in .\python, your system Python is untouched)
       - yt-dlp (latest)            -> .\bin
       - FFmpeg + FFprobe           -> .\bin
       - Deno (JS runtime used by yt-dlp to solve YouTube's challenges) -> .\bin
     A "Windows-DLP" icon is placed on your Desktop and the app opens when done.

HOW THE INSTALLER PROTECTS YOU
  Before it starts
    - Refuses to run from inside a zip, from a folder Windows will not let it write
      to, or from a path with the characters  % ^ & !  (and tells you what to do).
    - Checks free disk space (about 1.5 GB) and the internet connection, and lets
      you retry, continue or quit.
    - Asks for administrator rights ONLY when the Visual C++ runtime is missing.
      If you decline, you can retry, continue without it, or quit.
    - Detects an earlier interrupted install (power cut, window closed) and repairs
      only what is needed. A second installer window is detected too.
  While it works
    - Every download goes to a temporary file first and is only kept when complete.
    - Every download is verified, and a file that cannot be verified is REFUSED,
      never waved through:
        * size, and "is it really a program / a valid zip with the right files";
        * SHA-256 for yt-dlp, FFmpeg and Deno. The expected value is either written
          in components.json or is the digest GitHub itself recorded for that exact
          release file. No checksum available = no install.
        * digital signature for Python and the Visual C++ runtime: it must be
          Valid and made by the right publisher (Python Software Foundation /
          Microsoft Corporation).
      A bad download is thrown away and tried again, up to 3 times per source
      (FFmpeg has a pinned build plus 2 "latest build" fallbacks).
    - FFmpeg and Deno are PINNED to a tested version listed in components.json, so a
      surprise upstream release cannot reach you. yt-dlp stays on "latest" because
      sites change weekly; it is still checked against its published SHA-256.
    - New programs are test-run BEFORE they replace anything.
    - Existing files are never deleted blindly: components that already work are
      skipped; old files are renamed to a backup and put back automatically if
      anything goes wrong; a damaged Python folder is kept as python.bak until the
      new one works.
    - If the yt-dlp update cannot be downloaded but you already have a working one,
      the install carries on with the working one.
    - Python is a PRIVATE copy. If you already have the same Python version
      installed, the installer tells you and asks before touching it.
  The setup window
    - While the files are fetched, a window shows the six steps, the file being
      downloaded with size, speed and time left, an overall percentage, and a
      "Show details" panel with the live log. Questions (for example about an existing
      Python) appear inside the window. Cancel stops after the current step and drops
      a half-finished download at once; nothing broken is left behind.
    - If anything fails, the window stays open with a plain-language message and an
      "Open log" button instead of vanishing.
    - It is only a display: INSTALL.bat does the work and keeps every safety rule
      above. If the window cannot start (or you set WDLP_NOUI=1) the installer talks in
      the console exactly as before.
    - Preview it without installing anything:
        powershell -NoProfile -ExecutionPolicy Bypass -Sta -File install-ui.ps1 -Demo
  Afterwards
    - Everything is tested once more. A full record is in install-log.txt.
    - If anything stops the install, it tells you which step failed and what to do.
      Running INSTALL.bat again is always safe.

COMPONENTS.JSON AND PIN-COMPONENTS.BAT
  components.json is the single list of what the installer downloads (version, address,
  expected SHA-256). To change a version, edit it. Pin-Components.bat (needs internet)
  downloads each pinned file once, compares it with GitHub's digest and writes the
  SHA-256 into components.json. From then on that exact hash is demanded on every
  install - even a replaced release file would be refused. Run it again after you
  change a version. Rolling "latest" entries cannot be pinned and are skipped.

VERIFY-INSTALLER.BAT (is anything missing or tampered with?)
  A separate tool; INSTALL.bat does not need it. Double-click it to check every program
  file (scripts, app code, browser extension, components.json) against
  integrity-manifest.json, which holds the SHA-256 of each file in this release.
    - Everything fine: it says so and stops.
    - A few files missing or changed: REPAIR - only those files are replaced.
    - Many files wrong (more than 20 percent, at least 6), or the manifest itself is
      damaged: REPLACE AS A WHOLE - every program file is put back from a clean copy,
      because that many bad files usually mean a bad extraction or copy.
  Clean files come from a Windows-DLP zip: one you name, one it finds next to this
  folder / in Downloads / Desktop / Documents, or a download address (source_url in
  the manifest, or the update address in update-config.json). A zip is used only when
  every file it supplies matches the manifest exactly. It never deletes anything:
  replaced files go to integrity-backup\<time>\, unknown program files to
  integrity-quarantine\<time>\, and a failure half way puts everything back.
  Your settings, queue, downloads, python\ and bin\ are never touched (it only reports
  whether the downloaded tools are there; INSTALL.bat fetches them).
  Options:  -CheckOnly (change nothing; exit code 1 if something is wrong)
            -Auto (no questions)   -Source "C:\path\Windows-DLP.zip" (or https address)
            -ManifestSha256 <hex>  (the manifest's SHA-256 as published by whoever gave
            you the app; the manifest's own hash is always printed)
  Limit: the manifest catches damage, missing files and edits to single files. Someone
  who changes a file AND the manifest is only caught if you compare the printed
  manifest hash with the published one. The in-app updater (signed) remains the
  trusted path for new versions.
  For publishers: "python Publisher\release_tool.py manifest" refreshes the manifest
  (release and Pin-Components.bat do it automatically). A test fails if it is stale.

EVERY TIME AFTER
  Double-click START.bat (or the Desktop icon).
  yt-dlp checks for updates automatically each time the app opens.
  START.bat and the app both notice missing or cut-off components and offer to repair
  them. If the app ever crashes, the reason is saved in crash.log.

USING THE APP
  1. Paste one or more links (one per line).
  2. Pick Category (MP3 / MP4 / MKV / your own) and a Code (quality preset).
     Want to see what a link offers first, or pick the quality yourself? Press
     "Quality..." (see PREVIEW & QUALITY below).
  3. Optional: tick what to ADD to this download under "Add" - Subtitles, Thumbnail, Metadata,
     Chapters (they are embedded in the file; Subtitles and Chapters are for video only). Your
     ticks are remembered.
  4. Choose where to save (see below), then click Download. Links run in parallel
     (set "Parallel" to choose how many at once; the Focus button gives one of them everything). A link already in the queue is
     not added twice.
  MP3 codes produce ONLY .mp3 files, MP4 codes produce ONLY .mp4 files.
  If a row ends with "WARNING: got .xxx", the code you used did not produce
  the promised file type - edit it under "Customize code...".

RECENT CHANGES (v16 fixes)
  - Links sent from the browser extension that fail on the first try are restarted by the app itself (after 4 s, then
    8 s; two tries). Turn off with "auto_retry": false in settings.json. The app also no longer stops its heartbeat while
    a question window is open (that made the extension start a second copy of the app), and browser downloads wait
    2.5 s before they start so a freshly opened app and network can settle.
  - "Restart all failed" button in the bottom bar (or Ctrl+Shift+R): one click restarts every Failed download.
    It is dimmed while nothing has failed and red with a count when something has.
  - Error Logs (right of the Downloads / Dashboard tabs): every failed download with an understandable report
    (what happened, why, what to do) or the raw output. Copy it, or save one or all as a text file.
    Setup is the default view; choosing a tab gives that area the room.
  - Customize code: paste an AI answer or a whole command - only the yt-dlp options are kept (Ctrl+Z undoes).
  - While installing, "See terminal log" shows the terminal. Changes are listed in "Update Logs.txt".
  - A link that is already on the list (running, waiting, failed, cancelled or finished) is NOT added again. A
    notification says what exists; a failed or paused one is continued instead, and its row is highlighted.
  - At most 2 downloads per site run at once and starts are 1.5 s apart (constants.py: MAX_PER_SITE, START_GAP), so a
    site does not refuse the PC for opening many connections together.
  - Plus Ultra: when it is OFF it does nothing. At start the app now also removes a leftover Plus Ultra firewall rule
    that no state file owns (such a rule would keep a program offline). PLUS-ULTRA-RESTORE.bat does the same.
  - Smaller text and more room: default font sizes 9 / 9 / 20 (were 10 / 10 / 26), taller rows, roomier buttons and
    sections. Saved settings still on the old defaults move once; sizes you chose yourself are kept (Appearance).

STANDARD (the automatic fallback)
  Every code has a "Standard" version: best audio / best video + audio, the SAME file type
  as the code, and nothing extra (no subtitles, thumbnail, metadata, chapters or custom
  sorting). It is shown under the code on the main screen.
  If a download fails because of the code or the extras you picked (for example a format
  that is not offered, or embedding a thumbnail or subtitles fails), the app retries it ONCE
  with Standard and marks the row "Standard". Problems that a different code cannot fix
  (site refusals, "too many requests", private videos, network, full disk, missing FFmpeg)
  are not retried. Untick "If it fails, retry with Standard" to turn this off. Restart on a
  row tries your chosen code and extras again.

SUPPORTED SITES (Facebook, Bilibili, LokLok and more)
  - Paste links from any of these - mixed together is fine, one per line. A line under the
    link box shows what was detected (e.g. "Detected: 2 Facebook, 1 Bilibili"), and
    "Supported sites" lists everything with a short tip for each.
  - Links pasted without "https://" are accepted for known sites (fb.watch/..., www.bilibili.com/...).
  - Built in: YouTube, Facebook (videos, Reels, Watch, fb.watch), Bilibili (bilibili.com,
    b23.tv, bilibili.tv), Instagram, TikTok, X / Twitter, Reddit, Vimeo, Dailymotion, Twitch,
    SoundCloud, Niconico, VK, HIDIVE, ADN, ABEMA, TVer, Tubi, Pluto TV, Internet Archive, and direct .m3u8 / .mpd stream links. yt-dlp knows hundreds of
    other sites too - any link it understands works even if it is not in the list.
  - The app adds what each site needs automatically (for example the Referer header that
    Bilibili expects) and, when a download fails, shows advice for that specific site.
  - Private, members-only or high-quality content (Facebook private/group videos, Bilibili
    1080p+, Instagram, ...) needs "Cookies" set to a browser where you are logged in.
  - LokLok is EXPERIMENTAL: yt-dlp has no LokLok support of its own. The app tries the page
    link; if it fails with "Unsupported URL":
      1. Play the video in your browser and press F12 > Network.
      2. Type "m3u8" (or "mp4") in the filter box and copy the address of the stream.
      3. Paste that address into the app instead of the page link.
    Stream addresses expire quickly, so copy a fresh one if it stops working. Streams that
    are protected by DRM cannot be downloaded by this app.
  - Please only download videos you have the right to save.

PREVIEW & QUALITY (the "Quality..." button)
  - Paste your links, press Quality... and the app looks every link up WITHOUT
    downloading: title, length, channel and the qualities that really exist.
  - "Highest possible" is always the first choice (for video it also shows the best
    resolution found, e.g. 2160p60). Then come the resolutions available for that
    video (MP3 codes: 320 / 256 / 192 / 128 kbps).
  - Tick the videos you want. For a playlist you get a checklist of every video
    instead of "everything or nothing".
  - "Quality for ticked rows" + Apply sets one quality for many rows at once; click
    a row's QUALITY cell to choose for that video only. If a video lacks the
    resolution you asked for, the best one below it is used.
  - "Add N to queue" sends exactly what you chose. The chosen quality is shown in
    the FORMAT column. Download (without Quality...) still uses the code as is.
  - A link that cannot be looked up (private video, bad link...) is shown in red
    with the full reason; you can still tick it to let the download try.

THE QUEUE IS REMEMBERED
  - Close the app or lose power in the middle of a batch: next time the app offers
    "Resume all", "Keep in list" (paused, tick them later) or "Discard".
  - Resuming continues from the data already saved - nothing is downloaded twice.
  - Failed downloads are restored too, so you can still read their errors.
    The list is stored in queue.json (finished downloads are not kept).

FILE NAMES
  Files are named   Title [video id].ext   The title is cut at 120 characters so the full
  path stays under Windows' 260-character limit, and the id means two different videos
  with the same title never overwrite or skip each other. Prefer plain names? Untick
  "Add the video ID to file names" (Save location panel). Names are always made safe for
  Windows (no  : ? " < > | * ).

FILES ARE CHECKED AFTER DOWNLOADING
  - Every finished file is opened with ffprobe: it must be readable, have the right
    tracks (audio for MP3 codes, video + audio for video codes), a real length, and
    - when you used Quality... - not be shorter than the video really is.
  - Status shows "Done - verified", "Done - check: <reason>" (yellow: e.g. silent
    video, audio and video lengths differ) or fails with "file check" (red: unreadable,
    empty, cut short). A failed file gets full details and a Restart tip.
  - Cover art inside MP3s is ignored, as it should be.
  - Titles with special characters (curly apostrophes, accents, emoji) are handled: the app asks
    yt-dlp for UTF-8 output and, if the log still shows a garbled name, finds the real file on disk.
  - "Deep check" additionally decodes the whole file with FFmpeg to find hidden
    corruption. It is slower (roughly real-time for long videos), so it is off by
    default. Untick "Check every file" to turn checking off entirely.

BANDWIDTH REVIEW & DOWNLOAD SIZES
  Sizes in the queue
    - SIZE column: before a download starts it shows the expected size (with ~) when you picked the
      quality through "Quality..."; while it runs it shows "downloaded / total" (e.g. 54.2 MB / 85.3 MB).
      A "+" means more files (usually the audio after the video) are still to come. When it is finished
      it shows the size of the saved file.
    - Video + audio downloads show each file's own progress inside the bar (e.g. 62% 50M/80M).
    - "DATA 54.2 MB of 310 MB+ (17%)" above the list is the whole queue: how much has arrived so far.
    - The DETAILS panel of a finished / failed row has a TRANSFER section: data downloaded, saved size,
      size of the video and audio files, average and peak speed.
  The "Bandwidth" button (or a click on the NOW / SESSION / TODAY text at the bottom right)
    - Cards: speed right now, this session, today, last 24 hours, last 7 days, all time.
    - Timeline: Last 24 hours, Today, Yesterday (one bar per hour), Last 7 days (hourly bars across
      7 days, tabulated per day) and Last 30 days (one bar per day). Hover a bar for that hour's amount.
    - Table: every hour (or day) with the data used, its share, a running total, the peak speed,
      finished downloads and the top site. BY SITE shows which sites used the data.
    - Export hourly CSV opens in Excel. Reset history erases the numbers (not your files).
  Good to know
    - Only the video / audio data that yt-dlp receives is counted. Page look-ups, thumbnails, tool updates
      and other programs are not. Sizes come from yt-dlp's progress text, so they can differ from the file
      on disk by a fraction of a percent; streams that only give an estimate are marked with ~.
    - Resuming a half-finished file does not count the part that was already on disk a second time.
    - The history is saved in usage.json (hourly detail for 365 days, the all-time total for good).

FOCUS MODE (all the bandwidth to ONE download)
  - Press the yellow "Focus" button (bottom right). The download you ticked or highlighted gets the whole
    connection; with nothing picked, the one that is furthest along gets it. If nothing is running yet,
    Focus is "armed" and the next download that starts gets it.
  - What happens: every other running download is paused cleanly (its partly downloaded data is kept),
    queued ones are held back, and the focused one is the only one using the network. If it starts while
    Focus is on, it also uses extra connections ("Focus boost", 8 parallel fragments where the site
    streams in pieces). The header turns gold, the row turns yellow and paused rows are dimmed.
  - Focus ends BY ITSELF - you never have to remember to switch it off - when the focused download:
      finishes, fails, is cancelled or removed, stops receiving data for 2 minutes, or has finished
      downloading and is only converting / checking the file (conversion needs no bandwidth).
    Everything that was paused or held then resumes automatically from where it stopped, in its
    original order. Press the button again at any time to switch Focus off by hand.
  - Honest limits: Focus cannot make a website send data faster - it removes the competition from this
    app's OTHER downloads. It does not change anything in Windows and does not touch other programs'
    traffic. Pressing Focus on a download that is already running does not restart it, so the extra
    connections only apply to downloads that start after Focus is on.

SAFETY NETS (so the app never hurts your other programs)
  - Nothing outside this app is changed: no Windows QoS, firewall or network settings. Once a download
    is over there is nothing to undo.
  - Polite mode (on by default): yt-dlp, FFmpeg and the file check run at LOW priority, so games,
    calls and browsers stay smooth while the app works. Untick "Polite" to turn it off.
  - Disk guard (on by default): when the save drive has under 512 MB free, downloads pause by
    themselves - a full drive breaks every program - and resume once about 768 MB is free.
  - A download that is converting or checking its file is never interrupted by Focus or the disk guard.
  - No background leftovers: a download program is always stopped when its job ends or breaks, and
    the animations slow right down when nothing is happening, so an idle app uses almost no CPU.

BROWSER EXTENSION (Chrome, Edge, Brave)  -  the "Browser" button
  What it does: sends the video, audio or stream on the page you are looking at to Windows-DLP.
  It sends a link ONLY when you click Send or use the right-click menu. Never automatically.

  Set up (once):
    1. Run Browser-Integration\Setup-Browser-Extension.bat  (or press "Browser" in the app).
       It registers the helper for your Windows user only. No admin rights, nothing system-wide.
    2. Open chrome://extensions  (Edge: edge://extensions, Brave: brave://extensions),
       turn on Developer mode, click "Load unpacked" and choose the Chrome-Extension folder.
       (Chrome's Web Store does not take video downloaders, so it is loaded this way.)
    To remove: run Browser-Integration\Remove-Browser-Integration.bat and remove the extension.

  Using it:
    - The toolbar icon shows a badge with the number of downloadable items found
      (green = sure, amber = probably, red DRM = protected video that cannot be downloaded).
    - Click the icon: "This page" lists the page itself, streams (.m3u8 / .mpd) seen in the network traffic with
      the page's Referer, media files, embedded players and og:video tags. "All links" lists every link on the
      page (filter box, duplicates removed). "Open tabs" sends several tabs at once.
    - Pick MP3 / MP4 and one of YOUR codes (the same presets as the app), then Send selected.
    - "Check with app" asks yt-dlp whether it can handle a link and shows the title and qualities.
    - Playlist links offer "This video only" or "Whole playlist".
    - Right-click a link, video, audio or page: Send to Windows-DLP > As video (MP4) / As audio (MP3).
    - The popup shows progress and "done" for your downloads. If the app is closed it is started for you.
    - Stream addresses expire within minutes: send them straight away.

  How it talks to the app (no network port is ever opened):
    Native Messaging: only this extension's fixed ID may start the helper (Browser-Integration\bridge.py). The helper
    writes one small request file into browser-queue\inbox; the app checks that folder every second and answers
    through browser-queue\status.json. A batch of more than 15 links always asks for confirmation in the app first.
    Fallback without the helper: windlp://add?url=... links. Any web page can fire such a link, so the app
    always asks before adding anything that arrives this way - one question at a time; after a "No" it stays quiet
    for 30 seconds (5 minutes after three refusals), and the helper accepts at most 5 such links a minute.

  Which links are accepted (same rules in the extension, the helper and the app - see urlpolicy.py):
    - http and https only; never a link with a user name or password in it.
    - Never an address on THIS PC or your local network (localhost, 192.168.x.x, 10.x.x.x, 169.254.x.x,
      "nas", *.local ... in any spelling such as 2130706433 or 0x7f.1), and never a name that secretly resolves to
      one. Otherwise a web page could make yt-dlp read from your router or a cloud-metadata address.
      Do you download from a NAS or media server on purpose? Tick "Allow local-network links from the browser"
      (Save location panel). Links you paste into the app yourself are never restricted.

  Permissions the extension asks for, and why:
    nativeMessaging (talk to the helper), contextMenus (right-click), storage (your choices),
    webRequest (only WATCHES requests to spot .m3u8 / .mpd / media; it cannot block or change anything),
    scripting (read a page that was open before the extension was installed), and access to http(s) pages
    (to see their media). It does NOT use the cookies permission: yt-dlp reads your browser login itself via
    the app's "Cookies" setting.
  DRM check: for stream addresses the extension downloads the small manifest once to see if it is protected
    (turn this off with the gear in the popup).
  What the popup sends (extension 1.2.0):
    - Only ONE row is ticked when the popup opens: the best way to get the video (the page of a known site, else an
      embedded player, else a media file, and only when nothing else exists a stream manifest).
    - Ticking another row REPLACES the choice, so exactly the video you pick is sent. To send several on purpose,
      tick "Pick several". The Send button shows how many will go ("Send selected (1)").
    - Stream manifests (.m3u8 / .mpd) are not needed when the page link already works - yt-dlp finds the streams
      itself, and sending both would download the video twice. They are folded away under "N stream manifests ...
      usually not needed" (click to show them), "Select all" never sweeps them up, and if a manifest is ticked
      together with the video it belongs to, it is left out and the popup says so. The app applies the same rule as
      a safety net. Manifests you choose on their own (nothing else) are sent as usual.
    - "Open tabs" no longer ticks every tab for you: tick the ones you want.
    After updating, open chrome://extensions and press the reload arrow on "Windows-DLP Sender" so the browser
    loads the new popup.

APPEARANCE: THEMES & FONTS (the "Appearance" button)
  - Themes: Tony Stark (the default: arc-reactor blue, gold and armour red), Cyberpunk (the original), Matrix, Synthwave, Dracula, Nord, Midnight Blue, Deep Ocean,
    Amber Terminal, Sunset, Forest, Solarized Dark, Monokai, Graphite, High Contrast and two light
    themes (Paper, Snow). Click one and the preview on the right shows it at once.
  - Fonts: choose ANY font installed on your PC for three places - the interface (buttons, labels,
    lists), the text boxes (link box, logs, details) and the logo in the header - each with its own size.
    You can type a font name or pick it from the list; "Show fixed-width fonts only" narrows the list.
    "Font sets" fills in ready-made combinations (Clean and modern, Big and easy to read, Compact ...).
  - Windows, tables and the header grow with the font size so bigger text still fits.
  - The header shows an arc reactor: it stays dark while idle; while something downloads its coils light up
    and three atoms circle the core, faster the higher the download speed. In Focus mode it turns gold.
  - The download table's columns share its width: resize the window and they stretch or shrink together;
    drag a column border and the columns next to it give or take the difference.
  - People who were still on the old default theme are moved to Tony Stark once; pick Cyberpunk again
    in Appearance if you prefer it.
  - Apply and restart: the app saves your queue, restarts itself and opens with the new look.
    Running downloads are saved and you are offered to resume them.
  - Reset to defaults brings back Tony Stark + Consolas. The choice is stored in settings.json
    (theme, ui_font, ui_size, text_font, text_size, title_font, title_size). A font that is not installed
    on the PC (e.g. settings copied from another computer) is replaced by Consolas automatically.

DIAGNOSTICS & REPAIR (the "Diagnostics" button)
  - Shows the version and health of Python, yt-dlp, FFmpeg, FFprobe and Deno, whether
    the save folder is usable, whether settings / presets / queue files are readable,
    and leftovers from an interrupted install or crashes.
  - Repair (run installer): saves your queue, closes the app and runs INSTALL.bat,
    which fixes only what is missing or damaged.
  - Copy report / Save support bundle (.zip): one file with the report, install-log.txt,
    crash.log and your settings - handy when asking for help. Your download links
    (queue.json) are only included if you say yes.

CHOOSING WHERE TO SAVE
  - Type or paste a path, or pick one of your recent folders from the drop-down.
  - Quick pick buttons jump to Downloads, Desktop, Music, Videos, Documents or the
    app folder in one click.
  - Browse... opens the Windows folder picker (it has a "Make New Folder" button).
  - A live line under the box tells you if the folder is usable, how much space is
    free, or that it will be created. Folders you cannot write to are caught before
    anything is downloaded.
  - Tick "Ask where to save every time" to get the folder picker on every Download.

CHOOSING DOWNLOADS: CHECKBOXES AND BUTTONS
  - Click the box in the first column to tick a download (or press Space on a
    highlighted row). Click the box in the column header to tick / untick all.
  - "Select:" buttons above the list tick All, None, Failed, Finished or Active.
  - The buttons at the bottom change with what you ticked:
      Cancel (n)    for queued or running downloads
      Continue (n)  for failed or cancelled downloads: resumes from the data
                    already saved, so nothing is downloaded twice
      Restart (n)   for failed, cancelled or finished downloads: deletes partial
                    data and starts again from 0% (asks first for finished ones)
      Delete (n)    takes ticked rows off the list, even failed/stuck/running ones (files are NOT deleted)
  - If nothing is ticked, the buttons act on the rows you have highlighted.

FLAKY CONNECTIONS AND "TOO MANY REQUESTS"
  Every download retries on its own: up to 10 times for a dropped connection or a failed
  fragment, with pauses that grow (1 s, 2 s, 4 s ... up to 30 s), and a connection that
  goes silent for 30 s is treated as failed and retried instead of hanging. A code can
  still set its own --retries / --socket-timeout; the code wins.
  If a site answers "429 Too many requests", the app waits before starting the next
  download (60 s, then 2, 4, 8 ... up to 10 minutes while it keeps happening), shows
  "RATE LIMITED" in the status bar, and runs only one download at a time for 15 minutes
  so the limit can clear.

WHEN A DOWNLOAD FAILS
  - A DETAILS panel opens under the list with the COMPLETE error text, any
    warnings, plain-language "what to try" tips and the last lines of output.
  - Click a row at any time to see its details. Long text is cut to 4 lines with a
    "Show more" button that grows the box downward ("Show less" folds it back).
  - Copy puts the whole text on the clipboard; Full log (or double-click a row)
    opens the complete yt-dlp log, which can be copied or saved to a file.

WHEN YOUTUBE BREAKS SOMETHING
  Click "Update yt-dlp" first. If it still fails, open "Customize code..." and
  edit / add a code (these are plain yt-dlp arguments).
  Codes are stored in presets.json, settings in settings.json.

MOVING OR RENAMING THE APP FOLDER
  You can rename or move the whole folder (close the app first). Nothing is lost:
    - Settings, codes, the queue, history and your default Downloads folder live inside the
      folder and travel with it. The app stores those paths as %APP%\... so they follow the folder.
      Folders OUTSIDE the app folder (for example D:\Videos) are left exactly as they are.
    - On the next start the app repairs the Desktop icon and the browser helper / windlp:// link,
      which Windows remembers by full path. A short note appears in the status bar when it did.
    - Files saved by an older version with full paths are re-pointed once. A copy of what the old
      folder had saved is kept as settings.json.before-move and queue.json.before-move.
  Two things Windows/Chrome keep to themselves:
    - The browser extension is loaded from a folder path. After a move, open chrome://extensions
      (edge://extensions) and click "Load unpacked" again on the NEW Chrome-Extension folder. It keeps
      the same ID, so your choices stay.
    - A shortcut you made yourself (not the Desktop icon from INSTALL.bat) must be re-made.
  Avoid names containing  % ^ & !  - the installer refuses them. Everything else is fine.
  Your data files: settings.json, presets.json, queue.json, usage.json, update-config.json, the
  Downloads folder and browser-queue. Copy those to move your setup into a fresh unzip.

UPDATING THE APP
  Diagnostics > "Check for app update" (and once a day by itself, if you leave that ticked).
  This only works when update-config.json holds an update address and the publisher's public key
  (see PUBLISHING UPDATES). An update is:
    - described by a small file that the publisher SIGNED. No valid signature = ignored, so a hacked
      web server or a man in the middle cannot push code to you;
    - checked against the signed SHA-256 and size, unpacked in a staging folder, rejected if it has
      unsafe paths, links, or Python files that do not compile;
    - installed by replacing PROGRAM files only. Settings, codes, queue, history, downloads, python\
      and bin\ are never touched. Old files go to update-backup\.
    - Version numbers must go up, so an old signed update cannot be replayed to downgrade you.
  If the new version cannot start three times in a row it is rolled back automatically.
  "Undo last update" in Diagnostics goes back by hand. When an update changes components.json, the
  app offers to run the installer so FFmpeg / Deno are brought to the new pinned versions.

PUBLISHING UPDATES (only if you hand this app to other people)
  1. Publisher\Make-Release.bat keygen        - once. Your private key is saved OUTSIDE the app
     folder (%USERPROFILE%\.windlp-signing). Back it up, never share or upload it. The public key is
     written into update-config.json.
  2. Change APP_VERSION in dlp\constants.py (for example "14.1"), then:
     Publisher\Make-Release.bat release 14.1 https://example.com/windlp/ --notes "What changed"
     (add --needs-install if components changed). It writes Publisher\dist\ with the zip,
     manifest.json and manifest.json.sig.
  3. Upload those three files to that https address.
  4. Set  "manifest_url": "https://example.com/windlp/manifest.json"  in update-config.json and give
     people that file together with the app (it carries your public key).
  Lose the private key and nobody can accept your updates until they get a new public key.

SECURITY NOTES
  - A code (quality preset) can never contain options that run programs or load settings from disk:
    --exec, --exec-before-download, --config-locations, --plugin-dirs, --external-downloader,
    --downloader, --use-postprocessor, --netrc-cmd, --js-runtimes, --ffmpeg-location, --batch-file,
    --load-info-json, --print-to-file, --alias, --update / -U, --cache-dir, -a (and shortened spellings).
    Customize code refuses them; a code in presets.json that has them is reported at start and will not run.
  - Downloads run with --ignore-config, so a stray yt-dlp.conf cannot add options behind your back.

TROUBLESHOOTING
  - Re-run INSTALL.bat to repair anything. It is safe to run at any time.
  - "STOPPED at step 2/6 Python runtime" although the Python installer reported code 0: the
    installer did nothing, usually because Windows still has an old registration of Python 3.12
    (from a deleted or moved Windows-DLP folder). Such a leftover cannot be uninstalled
    directly (error 1603), so the installer repairs it first and then removes it. By hand:
    Settings > Apps > "Python 3.12.x (64-bit)" > Modify > Repair, then Uninstall.
    install-log.txt lists what was found. Tip: uninstall the private Python (or run INSTALL.bat
    in the new place) before deleting or moving the Windows-DLP folder.
  - "Sign in to confirm you're not a bot" -> set "Cookies" to a browser where you
    are logged in to YouTube, then press Continue.
  - If antivirus removes a file from .\bin, allow this folder and run INSTALL.bat.
  - Needs 64-bit Windows 10/11 and an internet connection.

PLUS ULTRA (all the bandwidth for ONE download)
  - Press Focus on a download. The Focus button is REPLACED by a glowing "Plus Ultra" button (stage 2),
    with a small "Exit Focus" button next to it. Click Plus Ultra again to switch only Plus Ultra off.
  - Plus Ultra silences the OTHER programs that use the network (Teams, Messenger, Discord, Copilot, OneDrive,
    launchers, torrent clients ...) while that download runs. When the download finishes, fails, is cancelled or
    Focus is turned off, everything is put back exactly as it was.
  - Settings: the "Plus Ultra" button next to Bandwidth / Appearance. There you choose the DEFAULT METHOD:
      Suspend         (recommended) freezes the other programs; they resume exactly where they stopped.
                      No administrator rights, nothing left behind.
      Firewall block  temporary Windows Firewall rules for those programs (needs administrator).
      Windows services  stops Windows Update / BITS / Delivery Optimization (needs administrator); these are never
                      stopped while an update or installer is running.
    FALLBACKS: if a method fails for a program (for example access denied), the next one is tried automatically.
    You also choose which programs, programs to never touch, a time limit, and whether to be asked first.
    "Test (changes nothing)" shows what WOULD be silenced.
  - It never touches the download, its files or its partial data. Never silenced, whatever you tick: Windows itself,
    anything inside the Windows folder, security software, VPNs, remote-access tools, command windows, this app and
    yt-dlp / ffmpeg.
  - Everything is put back by ANY of these: the download ending, Focus off, closing the app, the time limit, a small
    watchdog if the app crashes, automatic repair at the next start, or PLUS-ULTRA-RESTORE.bat (double-click it if
    anything ever seems stuck). Every change is written to plus_ultra_state.json BEFORE it is made; plus_ultra.log
    keeps a record.
  - Frozen programs look "Not responding" until they resume - that is normal. Do not use it during a call or
    meeting you need (untick that program in the confirmation list).

DASHBOARD TAB
  Click DASHBOARD under the banner (or press Ctrl+2; Ctrl+1 goes back to DOWNLOADS). It shows what you downloaded:
    - five cards: data downloaded, number of downloads, top website, peak speed, active days - each with the change
      compared with the period before;
    - DATA OVER TIME: one bar per hour / day / week / month, stacked and coloured by website;
    - SHARE BY WEBSITE: a ring with the same colours; TOP WEBSITES: a ranking with data and number of downloads;
    - WHEN YOU DOWNLOAD: a weekday x hour heat map. Hover bars and squares for details.
  Every website keeps ONE colour in every chart. "Other sites" (everything outside your top N) is always grey.
  Customise the timetable:
    TIME RANGE   Last 24 hours / 7 / 30 / 90 days, This month, This year, All time, or Custom (type two dates as
                 year-month-day, e.g. 2026-11-01). The arrows step back and forward through time.
    BARS         Auto picks a sensible size; or choose Hour / Day / Week / Month.
    SHOW         Data size or Downloads (number of finished downloads).
    TOP SITES    How many websites are listed before the rest are grouped into "Other sites" (1 - 12).
    Compare      Turns the change-versus-before figures on or off.
  Export CSV saves what you see for Excel. The tab remembers how you left it and updates live while downloading.
  Motion: when the tab opens or you change the range, the bars grow in one after another, the ring sweeps round, the
  ranking slides out, the heat map lights up and the cards count up. While a download runs, the pictures glide from
  the old numbers to the new ones instead of jumping, and the hover highlight glides from bar to bar. The pace is
  tied to the clock, so a slow PC skips frames instead of getting slower. Untick "Animations" to turn it all off.
  The history is kept for 365 days. Download counts per website are collected from this version on; older
  downloads appear as "Unknown (older data)" in the Downloads view (the Data size view is complete).

SKIP VIDEOS I ALREADY DOWNLOADED
  Tick the box under "Save location" and the app remembers every finished video in download-archive.txt. Paste an
  old link, or a playlist you have partly downloaded, and only the new videos are fetched; the rest show as
  "Skipped - already in your archive" (counted as skipped duplicates, not as downloads). Restart on a download
  always fetches it again. "Forget all" empties the list (a backup, download-archive.txt.bak, is kept; rename it
  back to undo). Your video files are never touched.

APP LOG
  app.log (next to app.py) records what the app did: starts, downloads finished or failed, retries, updates, low
  disk space, and any error - including errors inside background tasks. It never contains web addresses. It keeps
  at most about 1.5 MB. The support zip (Diagnostics) includes it. For more detail set "debug_log": true in
  settings.json.

TESTS (for anyone changing the code)
  Double-click RUN-TESTS.bat. It runs over 200 automatic checks in a few seconds with nothing installed and
  nothing changed: the argument safety rules, site and link recognition, quality options, the bandwidth history,
  all Dashboard numbers and animations, the charts, the archive handling, the browser extension's
  selection rules (these need Node.js and are skipped without it), the log and the self-updater's file list. The window
  code is checked against a stand-in for tkinter, so no screen is needed.

PROGRAM LAYOUT (for anyone who wants to change the code)
  app.py                 Launcher only: update crash-guard, then starts dlp.main. START.bat runs this file.
  dlp\constants.py       Paths, regular expressions, default codes/settings, tuning numbers (APP_VERSION lives here).
  dlp\util.py            JSON read/write, size/duration formatting, small text helpers.
  dlp\args.py            yt-dlp argument cleaning, blocked flags, the Subtitles/Thumbnail/... extras.
  dlp\process.py         Child processes: environment, path lookup, kill-tree.
  dlp\folders.py         Windows known folders and output-folder cleaning.
  dlp\settings.py        settings.json, portable %APP% paths, browser-integration path refresh.
  dlp\disk.py            Folder write checks and free space.
  dlp\sites.py           Supported sites, link detection, friendly error hints.
  dlp\formats.py         Quality options, size estimates, yt-dlp info parsing.
  dlp\probe.py           Fetching video info and verifying finished files.
  dlp\diagnostics.py     Diagnostics report and support zip.
  dlp\usage.py           Bandwidth history and report maths.
  dlp\job.py             One download: the yt-dlp process, progress, retries, verification.
  dlp\optional.py        Plus Ultra / urlpolicy / appupdate - each is None if its file is missing.
  dlp\main.py            Entry point and crash-log safety net.
  dlp\archive.py         The download archive: count, back up, forget.
  dlp\bridgefilter.py    Leaves out stream manifests that arrive together with the video they belong to.
  dlp\log.py             app.log: rolling log file, error hooks.
  dlp\dashdata.py        Dashboard maths: ranges, bar sizes, per-site totals, comparisons (no GUI).
  dlp\ui\charts.py       Dashboard charts drawn on a canvas (palette and fonts come in from outside).
  dlp\ui\dashboard.py    The Dashboard page: controls, cards, hover, refresh.
  tests\                 Automatic tests (RUN-TESTS.bat). tests\fake_tk is a stand-in for tkinter.
  dlp\ui\theme.py       Themes, palettes, fonts, sizing. Other files read colours as T.BG, T.CYAN, ...
  dlp\ui\widgets.py     Themed combobox and the neon buttons.   dlp\ui\banner.py  The animated header.
  dlp\ui\dialogs\       One file per dialog window.
  dlp\ui\window\        The main window. main_window.py is the App class; everything else it does is split
                         into one mixin per area (layout, tabs, archive, detail, codes, outdir, queue,
                         actions, table, focus, ultra, updates, bridge, tools). To find a feature, look for the area.
