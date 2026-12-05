# PyInstaller の設定（Windows で実行する）: pyinstaller packaging/examapp.spec
# 出力: dist/過去問テスト採点/（フォルダ形式。起動が速く、ウイルス対策ソフトの誤検知も少ない）
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, collect_submodules

ROOT = Path(SPECPATH).parent
APP = ROOT / "src" / "examapp"

datas = [
    (str(APP / "ui"), "examapp/ui"),
    (str(APP / "migrations"), "examapp/migrations"),
    (str(APP / "data"), "examapp/data"),
    (str(APP / "models"), "examapp/models"),   # 手書きの読取モデル（ONNX）
]
if (APP / "assets").exists():
    datas.append((str(APP / "assets"), "examapp/assets"))
datas += collect_data_files("reportlab")
datas += collect_data_files("pypdfium2_raw") + collect_data_files("pypdfium2")
binaries = collect_dynamic_libs("pypdfium2_raw") + collect_dynamic_libs("zxingcpp") + collect_dynamic_libs("onnxruntime")

a = Analysis(
    [str(APP / "__main__.py")],
    pathex=[str(ROOT / "src")],
    datas=datas,
    binaries=binaries,
    hiddenimports=collect_submodules("examapp") + collect_submodules("alembic") + ["webview.platforms.edgechromium", "watchdog.observers.read_directory_changes", "keyring.backends.Windows"],
    excludes=["tkinter", "matplotlib", "pytest", "torch", "onnx"],
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="過去問テスト採点",
    console=False,
    icon=str(ROOT / "packaging" / "app.ico") if (ROOT / "packaging" / "app.ico").exists() else None,
)
coll = COLLECT(exe, a.binaries, a.datas, name="過去問テスト採点")
