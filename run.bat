@echo off
echo === Voxel Foundry ===
echo.
echo Installation des dependances...
py -m pip install -r requirements.txt --quiet
echo.
echo Demarrage du serveur...
echo Ouvrez http://localhost:5000 dans votre navigateur pour jouer !
echo.
py -m server.main
pause
