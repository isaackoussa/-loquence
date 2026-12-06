@echo off
rem A lancer UNE fois avec un clic droit > "Executer en tant quadministrateur".
rem Autorise les autres ordinateurs du reseau local a joindre le logiciel (port 8000).
netsh advfirewall firewall add rule name="Gestion du parc (port 8000)" dir=in action=allow protocol=TCP localport=8000 profile=private,domain
pause
