[app]
title = DocReader
package.name = docreader
package.domain = org.example
source.dir = .
source.include_exts = py,kv
version = 0.1
requirements = python3==3.11.9,hostpython3==3.11.9,kivy,pypdf,android
orientation = portrait
fullscreen = 0

android.permissions = READ_EXTERNAL_STORAGE,WRITE_EXTERNAL_STORAGE,MANAGE_EXTERNAL_STORAGE
android.api = 36
android.minapi = 24
android.ndk = 28c
android.archs = arm64-v8a
android.accept_sdk_license = True

p4a.branch = v2026.05.09

[buildozer]
log_level = 2
warn_on_root = 1
