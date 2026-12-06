[app]
title = DocReader
package.name = docreader
package.domain = org.example
source.dir = .
source.include_exts = py,kv
version = 0.1
requirements = python3,kivy==2.3.0,pypdf,android
orientation = portrait
fullscreen = 0

android.permissions = READ_EXTERNAL_STORAGE,WRITE_EXTERNAL_STORAGE,MANAGE_EXTERNAL_STORAGE
android.api = 34
android.minapi = 24
android.archs = arm64-v8a
android.accept_sdk_license = True

[buildozer]
log_level = 2
warn_on_root = 1
