[app]
title = TradeSphere
package.name = tradesphere
package.domain = org.tradesphere

source.dir = .
source.include_exts = py,png,jpg,jpeg,ico,txt,json,ttf,md,pem
source.exclude_dirs = .git,.venv,venv,build,dist,scripts,__pycache__,.pytest_cache,.idea,.vscode

version = 0.9.5
requirements = python3,sqlite3,kivy==2.3.2,python-dotenv,pillow,pypdf2,beautifulsoup4,certifi

orientation = portrait
fullscreen = 0
presplash.filename = %(source.dir)s/assets/presplash.png
icon.filename = %(source.dir)s/assets/icon_512.png

android.permissions = INTERNET,READ_EXTERNAL_STORAGE,READ_MEDIA_IMAGES
android.api = 34
android.minapi = 21
android.ndk = 25b
android.archs = arm64-v8a, armeabi-v7a
android.allow_backup = True
android.accept_sdk_license = True

[buildozer]
log_level = 2
warn_on_root = 1
