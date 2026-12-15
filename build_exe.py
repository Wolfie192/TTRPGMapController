import PyInstaller.__main__

PyInstaller.__main__.run([
    "main.py",
    "--name=TTRPG_MapTool",
    "--onefile",
    "--windowed",
    "--clean",
    "--add-data=styles.qss;.",
    "--hidden-import=PyQt6.QtSvg",
    "--hidden-import=PyQt6.QtSvgWidgets",
])