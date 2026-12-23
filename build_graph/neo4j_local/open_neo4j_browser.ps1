$ErrorActionPreference='Stop'
$root=$PSScriptRoot
$python=(Get-Command python).Source
$code='import sys;sys.path.insert(0,sys.argv[1]);from setup_local_neo4j import credentials;print(credentials())'
$password=& $python -c $code $root
Set-Clipboard -Value $password.Trim()
Start-Process 'http://localhost:7474/browser/'
Add-Type -AssemblyName PresentationFramework
[System.Windows.MessageBox]::Show('用户名：neo4j。密码已复制到剪贴板，可直接粘贴。连接地址：bolt://localhost:7687。数据库：neo4j。','Neo4j登录') | Out-Null
