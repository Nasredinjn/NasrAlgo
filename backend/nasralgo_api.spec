# Build with: pyinstaller backend/nasralgo_api.spec
# The executable is a local-only sidecar launched by Tauri.
a = Analysis(['nasralgo_api.py'], pathex=['.'], binaries=[], datas=[('interpreter/grammar.lark', 'interpreter')], hiddenimports=['uvicorn.logging', 'uvicorn.loops.auto', 'uvicorn.protocols.http.auto'], hookspath=[])
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, a.binaries, a.zipfiles, a.datas, name='nasralgo-api', console=False)
