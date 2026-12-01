unset ARTISAN_CXX ARTISAN_CXXFLAGS ARTISAN_LDFLAGS ARTISAN_CXXSTD
_artisan_dir=$("$CONDA_PREFIX/bin/python" -c 'import importlib.util, pathlib; print(pathlib.Path(importlib.util.find_spec("artisan").origin).parent)')
case "$PATH" in
    "$_artisan_dir/assets/scripts:"*) PATH=${PATH#*:} ;;
esac
export PATH
unset _artisan_dir
