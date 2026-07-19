@echo off
setlocal
title Voxel Foundry - Acces amis

where cloudflared >nul 2>nul
if errorlevel 1 (
  echo [ERREUR] cloudflared est requis pour creer le tunnel HTTPS.
  echo Installez-le puis relancez ce fichier : https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/downloads/
  pause
  exit /b 1
)

if not exist .env (
  echo [ERREUR] Copiez .env.example vers .env et configurez FRIEND_ACCESS_CODE.
  pause
  exit /b 1
)

findstr /R /C:"^FRIEND_ACCESS_CODE=.." .env >nul
if errorlevel 1 (
  echo [ERREUR] Definissez un FRIEND_ACCESS_CODE d'au moins deux caracteres dans .env.
  pause
  exit /b 1
)

py -m pip install -r requirements.txt --quiet
start "Voxel Foundry Server" cmd /k "cd /d %~dp0 && py -m server.main"
timeout /t 3 /nobreak >nul
echo.
echo Le tunnel va afficher une adresse HTTPS a partager avec vos amis.
echo Gardez cette fenetre ouverte pendant la partie.
echo.
cloudflared tunnel --url http://localhost:5000
pause
