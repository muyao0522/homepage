@echo off
"C:\Windows\System32\OpenSSH\ssh.exe" -i "C:\Users\Muyao\.ssh\id_rsa" -o IdentitiesOnly=yes -o StrictHostKeyChecking=no -o UserKnownHostsFile="C:\Users\Muyao\Desktop\sale_agent\.ssh_known_hosts" %*
