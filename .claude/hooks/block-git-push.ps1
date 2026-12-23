# PreToolUse hook: exit 2 blocks the call. Unreadable input is blocked too (fail closed).
$ErrorActionPreference = 'Stop'
function Deny([string]$why) { [Console]::Error.WriteLine($why); exit 2 }
try {
    $cmd = [string](([Console]::In.ReadToEnd() | ConvertFrom-Json).tool_input.command)
} catch { Deny 'block-git-push: could not read the hook input, so the command was blocked.' }
if ([string]::IsNullOrWhiteSpace($cmd)) { Deny 'block-git-push: no command found in the hook input, so the call was blocked.' }

$val = '(?:"[^"]*"|''[^'']*''|\S+)'
$opt = '(?:\s+(?:(?:-[Cc]|--git-dir|--work-tree|--namespace|--exec-path)\s+' + $val + '|--?[\w-]+(?:=' + $val + ')?))*'
$rules = @(
    ('(?i)(?<![\w.-])git(?:\.exe)?["'']?' + $opt + '\s+["'']?(?:(?:subtree|lfs)\s+push|push|send-pack)(?![\w-])'),
    '(?i)(?<![\w.-])gh(?:\.exe)?["'']?\s+(?:release\s+(?:create|upload|edit|delete)|repo\s+sync|pr\s+(?:create|merge)|api\b)',
    '(?i)alias\.[\w-]+["'']?[\s=]+.*\b(?:push|send-pack)\b'
)
foreach ($rule in $rules) {
    if ($cmd -match $rule) {
        Deny 'Blocked: publishing is reserved for the owner. Do not work around this. Give the owner the git commands to run.'
    }
}
exit 0
