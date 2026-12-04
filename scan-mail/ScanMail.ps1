# Windows PowerShell 5.1, no third-party dependencies.
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
[System.Windows.Forms.Application]::EnableVisualStyles()
$ErrorActionPreference = 'Stop'
$base = Join-Path $env:LOCALAPPDATA 'ScanMailCanon'
New-Item -ItemType Directory -Force -Path $base | Out-Null
$configPath = Join-Path $base 'config.json'
$statePath = Join-Path $base 'state.json'
$script:state = @{ folder = ''; files = @{} }
$script:observed = @{}
$script:busy = $false
$script:running = $false

function Save-Json($path, $data) {
    $tmp = "$path.tmp"
    [IO.File]::WriteAllText($tmp, ($data | ConvertTo-Json -Depth 8), (New-Object Text.UTF8Encoding($false)))
    if (Test-Path -LiteralPath $path) { [IO.File]::Replace($tmp, $path, $null) } else { [IO.File]::Move($tmp, $path) }
}
function Save-State { Save-Json $statePath $script:state }
function Log($text) {
    $log.AppendText("$(Get-Date -Format 'HH:mm:ss')  $text`r`n")
}
function Msg($text) { [Windows.Forms.MessageBox]::Show($text, 'ScanMail') | Out-Null }
function Label-At($text, $x, $y, $w) {
    $c = New-Object Windows.Forms.Label; $c.Text=$text; $c.SetBounds($x,$y,$w,22); $form.Controls.Add($c)
}
function Input-At($x,$y,$w) {
    $c = New-Object Windows.Forms.TextBox; $c.SetBounds($x,$y,$w,23); $form.Controls.Add($c); return $c
}
function Button-At($text,$x,$y,$w) {
    $c = New-Object Windows.Forms.Button; $c.Text=$text; $c.SetBounds($x,$y,$w,30); $form.Controls.Add($c); return $c
}
$form = New-Object Windows.Forms.Form
$form.Text='ScanMail — отправка сканов'; $form.ClientSize=New-Object Drawing.Size(700,590)
$form.StartPosition='CenterScreen'; $form.FormBorderStyle='FixedDialog'; $form.MaximizeBox=$false
Label-At 'Папка со сканами:' 15 18 160
$folder=Input-At 175 15 410
$browse=Button-At 'Выбрать…' 592 12 90
Label-At 'Ваш адрес Mail.ru:' 15 53 160
$from=Input-At 175 50 410
Label-At 'Адрес получателя:' 15 88 160
$to=Input-At 175 85 410
Label-At 'Пароль приложения:' 15 123 160
$password=Input-At 175 120 410; $password.UseSystemPasswordChar=$true
Label-At 'Тема письма:' 15 158 160
$subject=Input-At 175 155 410; $subject.Text='Скан документа'
$save=Button-At 'Сохранить настройки' 15 195 170
$start=Button-At 'Начать наблюдение' 195 195 160
$stop=Button-At 'Остановить' 365 195 125; $stop.Enabled=$false
$retry=Button-At 'Повторить ошибки' 500 195 182
Label-At 'Журнал работы:' 15 238 200
$log=New-Object Windows.Forms.TextBox; $log.SetBounds(15,260,667,250); $log.Multiline=$true; $log.ReadOnly=$true; $log.ScrollBars='Vertical'; $form.Controls.Add($log)
Label-At 'Не закрывайте окно во время работы. Старые PDF при первом запуске не отправляются.' 15 520 665
Label-At 'Ошибки не повторяются автоматически — сначала проверьте почту получателя.' 15 545 665

if (Test-Path -LiteralPath $statePath) {
    try {
        $raw=Get-Content -LiteralPath $statePath -Raw -Encoding UTF8 | ConvertFrom-Json
        $script:state.folder=[string]$raw.folder
        if ($null -ne $raw.files) { foreach ($p in $raw.files.PSObject.Properties) { $script:state.files[$p.Name]=[string]$p.Value } }
    } catch { Msg 'Не удалось прочитать журнал отправки. Программа остановлена, чтобы не отправить дубликаты.'; exit 1 }
}
if (Test-Path -LiteralPath $configPath) {
    try {
        $cfg=Get-Content -LiteralPath $configPath -Raw -Encoding UTF8 | ConvertFrom-Json
        $folder.Text=$cfg.folder; $from.Text=$cfg.from; $to.Text=$cfg.to; $subject.Text=$cfg.subject
        if ($cfg.password) {
            $sec=ConvertTo-SecureString $cfg.password
            $ptr=[Runtime.InteropServices.Marshal]::SecureStringToBSTR($sec)
            try { $password.Text=[Runtime.InteropServices.Marshal]::PtrToStringBSTR($ptr) } finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($ptr) }
        }
    } catch { Msg 'Не удалось прочитать настройки или пароль. Введите их заново под той же учётной записью Windows.' }
}
function Get-Key($file) {
    # The version identifies a particular filename and completed file contents metadata.
    $s = $file.FullName.ToLowerInvariant() + '|' + $file.Length + '|' + $file.LastWriteTimeUtc.Ticks
    $sha=[Security.Cryptography.SHA256]::Create()
    try { return ([BitConverter]::ToString($sha.ComputeHash([Text.Encoding]::UTF8.GetBytes($s)))).Replace('-','') } finally { $sha.Dispose() }
}
function Validate-Settings {
    if (-not (Test-Path -LiteralPath $folder.Text -PathType Container)) { throw 'Выберите существующую папку.' }
    $null=New-Object System.Net.Mail.MailAddress($from.Text.Trim())
    $null=New-Object System.Net.Mail.MailAddress($to.Text.Trim())
    if ([string]::IsNullOrWhiteSpace($password.Text)) { throw 'Введите пароль внешнего приложения Mail.ru.' }
}
function Send-File($file) {
    # SmtpClient.EnableSsl implements STARTTLS, not implicit TLS on port 465.
    # Mail.ru supports SMTP with STARTTLS on 587; using raw TLS on 465 below instead.
    $client=$null; $tls=$null; $reader=$null; $writer=$null
    try {
        $mail=New-Object System.Net.Mail.MailMessage
        $mail.From=New-Object System.Net.Mail.MailAddress($from.Text.Trim())
        $mail.To.Add($to.Text.Trim()); $mail.Subject=$subject.Text; $mail.SubjectEncoding=[Text.Encoding]::UTF8
        $mail.Body='Скан документа во вложении.'; $mail.BodyEncoding=[Text.Encoding]::UTF8
        # Construct MIME with attachment as base64. Limit memory usage for large scans.
        if ($file.Length -gt 20MB) { throw 'Файл больше 20 МБ. Уменьшите размер скана.' }
        $bytes=[IO.File]::ReadAllBytes($file.FullName)
        $boundary='scanmail_'+[Guid]::NewGuid().ToString('N')
        $encodedSubject='=?UTF-8?B?'+[Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($subject.Text))+'?='
        $encodedName='=?UTF-8?B?'+[Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($file.Name))+'?='
        $body=[Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes('Скан документа во вложении.'),[Base64FormattingOptions]::InsertLineBreaks)
        $attachment=[Convert]::ToBase64String($bytes,[Base64FormattingOptions]::InsertLineBreaks)
        $mime="From: $($from.Text.Trim())`r`nTo: $($to.Text.Trim())`r`nSubject: $encodedSubject`r`nMIME-Version: 1.0`r`nContent-Type: multipart/mixed; boundary=`"$boundary`"`r`n`r`n--$boundary`r`nContent-Type: text/plain; charset=utf-8`r`nContent-Transfer-Encoding: base64`r`n`r`n$body`r`n--$boundary`r`nContent-Type: application/pdf`r`nContent-Disposition: attachment; filename=`"$encodedName`"`r`nContent-Transfer-Encoding: base64`r`n`r`n$attachment`r`n--$boundary--`r`n"
        $client=New-Object Net.Sockets.TcpClient
        $ar=$client.BeginConnect('smtp.mail.ru',465,$null,$null)
        if (-not $ar.AsyncWaitHandle.WaitOne(15000)) { throw 'Время ожидания подключения SMTP истекло.' }
        $client.EndConnect($ar); $client.ReceiveTimeout=30000; $client.SendTimeout=30000
        $tls=New-Object Net.Security.SslStream($client.GetStream(),$false)
        $tls.ReadTimeout=30000; $tls.WriteTimeout=30000; $tls.AuthenticateAsClient('smtp.mail.ru')
        $reader=New-Object IO.StreamReader($tls,[Text.Encoding]::ASCII)
        $writer=New-Object IO.StreamWriter($tls,[Text.Encoding]::ASCII); $writer.NewLine="`r`n"; $writer.AutoFlush=$true
        function Read-Reply($expected) {
            do { $line=$reader.ReadLine(); if ($null -eq $line -or $line.Length -lt 4) { throw 'Сервер SMTP закрыл соединение.' }; $code=$line.Substring(0,3) } while ($line[3] -eq '-')
            if ($expected -notcontains $code) { throw "Ошибка SMTP: $line" }
        }
        function Command($text,$expected) { $writer.WriteLine($text); Read-Reply $expected }
        Read-Reply @('220'); Command 'EHLO scanmail.local' @('250')
        Command 'AUTH LOGIN' @('334')
        Command ([Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($from.Text.Trim()))) @('334')
        Command ([Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($password.Text))) @('235')
        Command ("MAIL FROM:<"+$from.Text.Trim()+">") @('250')
        Command ("RCPT TO:<"+$to.Text.Trim()+">") @('250','251')
        Command 'DATA' @('354'); $writer.Write($mime); $writer.WriteLine('.'); Read-Reply @('250')
        # Server acceptance is the success point. Do not turn a QUIT failure into a retry.
        try { $writer.WriteLine('QUIT') } catch {}
    } finally {
        if ($mail) { $mail.Dispose() }; if ($writer) { $writer.Dispose() }; if ($reader) { $reader.Dispose() }; if ($tls) { $tls.Dispose() }; if ($client) { $client.Close() }
    }
}
$browse.Add_Click({ $d=New-Object Windows.Forms.FolderBrowserDialog; if ($d.ShowDialog() -eq 'OK') { $folder.Text=$d.SelectedPath }; $d.Dispose() })
$save.Add_Click({
    try {
        Validate-Settings
        $secure=ConvertTo-SecureString $password.Text -AsPlainText -Force
        Save-Json $configPath @{ folder=$folder.Text; from=$from.Text.Trim(); to=$to.Text.Trim(); subject=$subject.Text; password=(ConvertFrom-SecureString $secure) }
        Log 'Настройки сохранены для текущего пользователя Windows.'
    } catch { Msg ("Ошибка настроек: " + $_.Exception.Message) }
})
$timer=New-Object Windows.Forms.Timer; $timer.Interval=5000
$start.Add_Click({
    try {
        Validate-Settings
        $path=[IO.Path]::GetFullPath($folder.Text).TrimEnd('\')
        if ($script:state.folder -ne $path) {
            $answer=[Windows.Forms.MessageBox]::Show('При первом запуске для этой папки существующие PDF будут пропущены. Отправляться будут только новые или изменённые PDF. Продолжить?', 'ScanMail', 'YesNo', 'Question')
            if ($answer -ne 'Yes') { return }
            $script:state=@{folder=$path; files=@{}}
            foreach ($f in Get-ChildItem -LiteralPath $path -File -Filter '*.pdf') { $script:state.files[(Get-Key $f)]='ignored' }
            Save-State
            Log 'Существующие PDF отмечены как пропущенные.'
        }
        $script:observed=@{}
        $script:running=$true; $timer.Start(); $start.Enabled=$false; $stop.Enabled=$true
        foreach ($c in @($folder,$browse,$from,$to,$password,$subject,$save)) { $c.Enabled=$false }
        Log 'Наблюдение запущено. Оставьте это окно открытым.'
        if (@($script:state.files.Values | Where-Object { $_ -eq 'sending' -or $_ -eq 'failed' }).Count -gt 0) { Log 'Есть ошибки или незавершённые отправки. Проверьте почту и при необходимости нажмите «Повторить ошибки».' }
    } catch { Msg ("Не удалось начать: " + $_.Exception.Message) }
})
$stop.Add_Click({ $timer.Stop(); $script:running=$false; $start.Enabled=$true; $stop.Enabled=$false; foreach ($c in @($folder,$browse,$from,$to,$password,$subject,$save)) { $c.Enabled=$true }; Log 'Наблюдение остановлено.' })
$retry.Add_Click({
    if (-not $script:running) { Msg 'Сначала запустите наблюдение.'; return }
    $answer=[Windows.Forms.MessageBox]::Show('Проверьте, не пришли ли эти письма: при сбое сервер мог принять письмо. Повторить ВСЕ ошибки и незавершённые отправки? Возможны дубликаты.', 'ScanMail', 'YesNo', 'Warning')
    if ($answer -ne 'Yes') { return }
    try {
        foreach ($k in @($script:state.files.Keys)) { if ($script:state.files[$k] -in @('failed','sending')) { $script:state.files.Remove($k) } }
        Save-State; $script:observed=@{}; Log 'Ошибки сброшены: соответствующие файлы будут обработаны снова.'
    } catch { $timer.Stop(); Msg ('Ошибка журнала, наблюдение остановлено: '+$_.Exception.Message) }
})
$timer.Add_Tick({
    if ($script:busy) { return }; $script:busy=$true
    try {
        foreach ($f in Get-ChildItem -LiteralPath $script:state.folder -File -Filter '*.pdf') {
            $key=Get-Key $f
            if ($script:state.files.ContainsKey($key)) { continue }
            if (-not $script:observed.ContainsKey($key)) { $script:observed[$key]=[DateTime]::UtcNow; continue }
            if (([DateTime]::UtcNow - $script:observed[$key]).TotalSeconds -lt 15) { continue }
            # Verify the scanner is not holding the file open for writing.
            try { $probe=[IO.File]::Open($f.FullName,'Open','Read','None'); $probe.Dispose() } catch { continue }
            $f.Refresh(); if ((Get-Key $f) -ne $key) { continue }
            $script:state.files[$key]='sending'; Save-State
            Log ('Отправка: ' + $f.Name)
            try { Send-File $f; $script:state.files[$key]='sent'; Save-State; Log ('Сервер принял письмо: ' + $f.Name) }
            catch { $script:state.files[$key]='failed'; Save-State; Log ('Ошибка или неизвестный результат: ' + $f.Name + ' — ' + $_.Exception.Message) }
        }
    } catch { $timer.Stop(); $script:running=$false; $start.Enabled=$true; $stop.Enabled=$false; foreach ($c in @($folder,$browse,$from,$to,$password,$subject,$save)) { $c.Enabled=$true }; Log ('Наблюдение остановлено: ' + $_.Exception.Message) }
    finally { $script:busy=$false }
})
$form.Add_FormClosing({ $timer.Stop() })
Log 'Укажите настройки, сохраните их и нажмите «Начать наблюдение».'
[void]$form.ShowDialog()
