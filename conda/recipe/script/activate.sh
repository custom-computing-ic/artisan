# Discover paths at activation time so the same package works on each platform.
_artisan_dir=$("$CONDA_PREFIX/bin/python" -c 'import importlib.util, pathlib; print(pathlib.Path(importlib.util.find_spec("artisan").origin).parent)')
_artisan_quote() { printf '%q' "$1"; }
export ARTISAN_CXX="$CONDA_PREFIX/bin/clang++"
if [ ! -x "$ARTISAN_CXX" ]; then
    echo "Artisan requires the Conda compiler: $ARTISAN_CXX" >&2
    unset -f _artisan_quote
    unset _artisan_dir ARTISAN_CXX
    return 1
fi
export ARTISAN_CXXFLAGS="-I $(_artisan_quote "$CONDA_PREFIX/include") -I $(_artisan_quote "$_artisan_dir/assets/cpp/include")"
while IFS= read -r _artisan_include; do
    [ -d "$_artisan_include" ] || continue
    ARTISAN_CXXFLAGS="$ARTISAN_CXXFLAGS -isystem $(_artisan_quote "$_artisan_include")"
done < <("$ARTISAN_CXX" -E -x c++ - -v </dev/null 2>&1 | awk '/^#include <\.\.\.> search starts here:/{inside=1; next} /^End of search list\./{inside=0} inside {sub(/^[[:space:]]+/, ""); sub(/ \(framework directory\)$/, ""); print}')
if [ "$(uname -s)" = Darwin ] && command -v xcrun >/dev/null 2>&1; then
    _artisan_sdk=$(xcrun --show-sdk-path 2>/dev/null || true)
    [ -z "$_artisan_sdk" ] || ARTISAN_CXXFLAGS="$ARTISAN_CXXFLAGS -isysroot $(_artisan_quote "$_artisan_sdk")"
fi
export ARTISAN_LDFLAGS="-L$(_artisan_quote "$CONDA_PREFIX/lib") -Wl,-rpath,$(_artisan_quote "$CONDA_PREFIX/lib") -lzmq"
export ARTISAN_CXXSTD=c++17
export PATH="$_artisan_dir/assets/scripts:$PATH"
unset _artisan_dir _artisan_include _artisan_sdk
unset -f _artisan_quote
