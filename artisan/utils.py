import ast as pyast
import ctypes
import clang.cindex as ci

# expose extra clang functions
funcs = [
         ('clang_Location_isFromMainFile',[ci.SourceLocation], ci.c_int),
         ('clang_getRemappings',[ci.c_interop_string], ci.c_object_p),
         ('clang_remap_getNumFiles', [ci.c_object_p], ctypes.c_int),
        ]
for f in funcs:
   ci.register_function(ci.conf.lib, f, ignore_errors=False)

def clang_location_str(loc:ci.SourceLocation):
   return f"{loc.file}: Ln {loc.line}, Col {loc.column}"

def token_id(token):
   return token.int_data[1]

def shape_type(type):
    # returns:
    #     => (base type, None): scalar
    #     => (base type, [10]): array of 10 elements, etc. 0 is undefined

    class ShapeType:
      def __init__(self, base_type, dim):
          self.base_type = base_type
          self.dim = dim

      def __repr__(self):
         return f"<{self.base_type.spelling}> {self.dim}"

    if type is None:
        return None

    if type.kind != ci.TypeKind.CONSTANTARRAY and type.kind != ci.TypeKind.VARIABLEARRAY:
        return ShapeType(type, None)

    size = []
    _type = type
    while _type.kind == ci.TypeKind.CONSTANTARRAY or _type.kind == ci.TypeKind.VARIABLEARRAY:
        dm = _type.get_array_size()
        if dm != -1:
            size.append(dm)
        else:
            arr = _type.spelling
            p0 = arr.index('[')
            p1 = arr.index(']')
            size.append(arr[p0+1:p1])
        _type = _type.get_array_element_type()
    return ShapeType(_type, size)

def get_basetype_from_typedef(t):
    type_decl = ci.conf.lib.clang_getTypeDeclaration(t) 
    base_type = ci.conf.lib.clang_getTypedefDeclUnderlyingType(type_decl)
    return base_type


# constant evaluation (clang_Cursor_Evaluate)
_EVAL_INT, _EVAL_FLOAT, _EVAL_OBJC_STR, _EVAL_STR, _EVAL_CF_STR = 1, 2, 3, 4, 5
_eval_funcs = [
    ('clang_Cursor_Evaluate', [ci.Cursor], ci.c_object_p),
    ('clang_EvalResult_getKind', [ci.c_object_p], ctypes.c_int),
    ('clang_EvalResult_isUnsignedInt', [ci.c_object_p], ctypes.c_uint),
    ('clang_EvalResult_getAsLongLong', [ci.c_object_p], ctypes.c_longlong),
    ('clang_EvalResult_getAsUnsigned', [ci.c_object_p], ctypes.c_ulonglong),
    ('clang_EvalResult_getAsDouble', [ci.c_object_p], ctypes.c_double),
    ('clang_EvalResult_getAsStr', [ci.c_object_p], ctypes.c_char_p),
    ('clang_EvalResult_dispose', [ci.c_object_p], None),
]
for f in _eval_funcs:
    ci.register_function(ci.conf.lib, f, ignore_errors=False)


def evaluate(cursor):
    """Evaluates a constant expression (or a variable's initializer) with Clang.
    Returns an int, float or str, or None if it is not a constant."""
    if cursor.kind == ci.CursorKind.STRING_LITERAL:
        # libclang does not evaluate a bare string literal: read its spelling
        text = cursor.spelling
        if len(text) >= 2 and text[0] == '"' and text[-1] == '"':
            try:
                value = pyast.literal_eval(text)
            except (ValueError, SyntaxError):
                return None
            return value if isinstance(value, str) else None
        return None
    if not (cursor.kind.is_expression() or cursor.kind == ci.CursorKind.VAR_DECL):
        return None
    lib = ci.conf.lib
    res = lib.clang_Cursor_Evaluate(cursor)
    if not res:
        return None
    try:
        kind = lib.clang_EvalResult_getKind(res)
        if kind == _EVAL_INT:
            if lib.clang_EvalResult_isUnsignedInt(res):
                return int(lib.clang_EvalResult_getAsUnsigned(res))
            return int(lib.clang_EvalResult_getAsLongLong(res))
        if kind == _EVAL_FLOAT:
            return float(lib.clang_EvalResult_getAsDouble(res))
        if kind in (_EVAL_OBJC_STR, _EVAL_STR, _EVAL_CF_STR):
            s = lib.clang_EvalResult_getAsStr(res)
            return None if s is None else s.decode("utf-8")
        return None
    finally:
        lib.clang_EvalResult_dispose(res)
