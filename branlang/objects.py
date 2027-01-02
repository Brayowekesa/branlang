# objects.py - BranLang classes and instances, shared by both engines.
# An engine makes an ObjClass from a class definition and fills in its methods (what a method is, is up to the engine).
# Python's operators on an ObjInstance call the class's __add__, __eq__, __str__, ... through ObjClass.engine.
import threading

from .natives import type_name
from .common import argument_count_message, to_text, RECURSION_MESSAGE

BINARY_DUNDERS = {
    '__add__': ('+', '__radd__'), '__sub__': ('-', '__rsub__'), '__mul__': ('*', '__rmul__'),
    '__div__': ('/', '__rdiv__'), '__mod__': ('%', None), '__pow__': ('**', None),
    '__lt__': ('<', None), '__gt__': ('>', None), '__le__': ('<=', None), '__ge__': ('>=', None),
}


def no_constructor_message(cls, got):
    """Error for new Oven(20, 30) when the class has no init method to take the values."""
    hint = " The method that makes an instance is called 'init', not '__init__'." if "__init__" in cls.methods else ""
    return argument_count_message(0, got) + hint


# A __str__ method may return another instance, whose __str__ is used then, and so on. If that never ends (it returns
# self), the calls have all returned, so the engines' limit on calls doesn't see it: this one stops it.
MAX_RETURNED_INSTANCES = 200


class _Returned(threading.local):
    depth = 0


_returned = _Returned()


class ObjClass:
    """A BranLang class. `engine` is the VM or the AST interpreter that made it, which has:
      call_method_of(instance, method, args)  run one of its methods
      Error                                   its error class
    bound_method is what looking up a method on an instance gives."""
    bran_type = "class"

    def __init__(self, name, engine, bound_method):
        self.name, self.methods, self.superclass = name, {}, None
        self.engine, self.bound_method = engine, bound_method
        self.statics = {}  # static methods, called on the class itself

    def inherit(self, superclass):
        """Take over the methods of superclass (any value: it must be a class). Its own are added after this."""
        if not isinstance(superclass, ObjClass):
            raise self.engine.Error(f"Class '{self.name}' can only inherit from a class.")
        self.methods.update(superclass.methods)
        self.statics.update(superclass.statics)
        self.superclass = superclass

    def method_for_super(self, instance, name):
        """super.name in a method of a subclass of this class, called on instance."""
        method = self.methods.get(name)
        if method is None: raise self.engine.Error(f"Superclass '{self.name}' has no method '{name}'.")
        return self.bound_method(instance, method)

    def __repr__(self):
        return f"<class {self.name}>"


class ObjInstance:
    """An instance of a BranLang class. Python operators on it dispatch to the
    class's __add__, __eq__, __str__, ... methods, run by the engine."""
    __slots__ = ('klass', 'fields')

    @property
    def bran_type(self):
        return self.klass.name

    def __init__(self, klass):
        self.klass, self.fields = klass, {}

    def _call(self, name, args):
        return self.klass.engine.call_method_of(self, self.klass.methods[name], args)

    def bran_len(self):
        """len(instance), via the class's __len__ method (used by the len() builtin)."""
        if '__len__' not in self.klass.methods:
            raise self.klass.engine.Error(f"len() needs a __len__ method, but class '{self.klass.name}' has none.")
        n = self._call('__len__', [])
        if not isinstance(n, int) or isinstance(n, bool) or n < 0:
            raise self.klass.engine.Error(f"__len__ of class '{self.klass.name}' must return a non-negative int, "
                          f"but returned {type_name(n)} '{to_text(n)}'.")
        return n

    def _binary(self, name, other):
        if name in self.klass.methods:
            return self._call(name, [other])
        symbol, reflected = BINARY_DUNDERS[name]
        if reflected and isinstance(other, ObjInstance) and reflected in other.klass.methods:
            return other._call(reflected, [self])
        raise self.klass.engine.Error(f"Unsupported operand for {symbol}: '{self.klass.name}' instance has no {name} method.")

    def _reflected(self, name, other):
        symbol = {'__radd__': '+', '__rsub__': '-', '__rmul__': '*', '__rdiv__': '/'}[name]
        if name in self.klass.methods:
            return self._call(name, [other])
        raise self.klass.engine.Error(f"Unsupported operand for {symbol}: '{self.klass.name}' instance has no {name} method.")

    def __add__(self, other): return self._binary('__add__', other)
    def __sub__(self, other): return self._binary('__sub__', other)
    def __mul__(self, other): return self._binary('__mul__', other)
    def __truediv__(self, other): return self._binary('__div__', other)
    def __mod__(self, other): return self._binary('__mod__', other)
    def __pow__(self, other): return self._binary('__pow__', other)
    def __lt__(self, other): return self._binary('__lt__', other)
    def __gt__(self, other): return self._binary('__gt__', other)
    def __le__(self, other): return self._binary('__le__', other)
    def __ge__(self, other): return self._binary('__ge__', other)
    def __radd__(self, other): return self._reflected('__radd__', other)
    def __rsub__(self, other): return self._reflected('__rsub__', other)
    def __rmul__(self, other): return self._reflected('__rmul__', other)
    def __rtruediv__(self, other): return self._reflected('__rdiv__', other)

    def __neg__(self):
        if '__neg__' in self.klass.methods:
            return self._call('__neg__', [])
        raise self.klass.engine.Error(f"Unsupported operand for unary -: '{self.klass.name}' instance has no __neg__ method.")

    def __eq__(self, other):
        if '__eq__' in self.klass.methods:
            return self._call('__eq__', [other])
        return self is other

    def __ne__(self, other):
        if '__ne__' in self.klass.methods:
            return self._call('__ne__', [other])
        if '__eq__' in self.klass.methods:
            return not self._call('__eq__', [other])
        return self is not other

    __hash__ = object.__hash__

    def bran_text(self):
        if '__str__' in self.klass.methods:
            text = self._call('__str__', [])
            if isinstance(text, str): return text
            if _returned.depth >= MAX_RETURNED_INSTANCES: raise self.klass.engine.Error(RECURSION_MESSAGE)
            _returned.depth += 1
            try: return to_text(text)
            finally: _returned.depth -= 1
        return f"<{self.klass.name} instance>"

    __str__ = __repr__ = bran_text


def is_private(key):
    return key.startswith('_') and not (key.startswith('__') and key.endswith('__'))


def get_member(obj, key, in_class):
    """obj[key] or obj.key of an instance or a class. in_class: whether the code that asks is inside a class."""
    if isinstance(obj, ObjInstance):
        klass = obj.klass
        Error = klass.engine.Error
        if not isinstance(key, str): raise Error("Property name must be a string.")
        if not in_class and is_private(key):
            raise Error(f"Cannot access private property '{key}' outside of a class.")
        if key in obj.fields: return obj.fields[key]
        method = klass.methods.get(key)
        if method is not None: return klass.bound_method(obj, method)
        if key in klass.statics:
            raise Error(f"'{key}' is a static method of class '{klass.name}'; call it on the class: {klass.name}.{key}(...)")
        raise Error(f"'{klass.name}' instance has no property '{key}'.")
    if key in obj.statics:
        if not in_class and is_private(key):
            raise obj.engine.Error(f"Cannot access private static method '{key}' outside of a class.")
        return obj.statics[key]
    raise obj.engine.Error(f"Use 'new {obj.name}(...)' to create an instance before accessing '{key}'.")


def set_property(instance, key, value, in_class):
    """instance[key] = value or instance.key = value"""
    Error = instance.klass.engine.Error
    if not isinstance(key, str): raise Error("Property name must be a string.")
    if not in_class and is_private(key):
        raise Error(f"Cannot access private property '{key}' outside of a class.")
    instance.fields[key] = value


def items_of(instance):
    """What `for item in instance` goes over: the array or object that the class's __iter__ method returns."""
    klass = instance.klass
    method = klass.methods.get('__iter__')
    if method is None:
        raise klass.engine.Error(f"Cannot loop over a '{klass.name}' instance: its class has no __iter__ method.")
    items = klass.engine.call_method_of(instance, method, [])
    if isinstance(items, (list, dict)): return items
    raise klass.engine.Error(f"__iter__ of class '{klass.name}' must return an array or object, but returned {type_name(items)}.")
