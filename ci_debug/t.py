import sys, ast, re, traceback, tempfile, os, warnings
from coconut.api import setup, parse
from coconut import match_explainer as me
from coconut.debugger import use_source_line_numbers
from coconut.tracebacks import register_remapped_code
warnings.simplefilter("ignore")
setup(line_numbers=True,target="sys")
d=tempfile.mkdtemp()
for i,(c,call) in enumerate([("match def f(a, int(b), *, c) = a","f()"),("match def f(a, int(b), *, c) = a","f(1, b=2, a=3)"),("def f((a, 1), _) = a","f((1, 1))"),("match def f(a) = a","f()"),("match def f(a, *, c) = a","f(c=1)")]):
    s=parse(c+"\nfailing = => "+call,"sys")
    for cell in (0,1):
        p=os.path.join(d,"m%d.py"%i); m={"__name__":"x","__file__":p}
        if cell:
            t=ast.parse(s); use_source_line_numbers(t,s,c+"\nfailing = => "+call); register_remapped_code("<c%d>"%i,s,c+"\nfailing = => "+call); exec(compile(t,"<c%d>"%i,"exec"),m)
        else:
            open(p,"w").write(s); exec(compile(s,p,"exec"),m)
        try: m["failing"]()
        except Exception as e:
            try: print(cell,call,me.get_explanation(e))
            except me.Unsure: print(cell,call,"UNSURE"); traceback.print_exc(limit=-4)

import dis
print("=" * 30, sys.version)
truth, describe, look = me.Explainer.truth, me.Explainer.describe, me.Explainer.look
def traced(name, func):
    def wrapper(self, node, *args):
        try: res = func(self, node, *args)
        except BaseException as err:
            print("  ", name, ast.dump(node)[:300], "raised", repr(err)); raise
        print("  ", name, ast.dump(node)[:300], "->", getattr(res, "__dict__", res)); return res
    return wrapper
for name in ("truth", "describe", "look", "describe_args", "truth_of_compare"):
    setattr(me.Explainer, name, traced(name, getattr(me.Explainer, name)))
c = "match def f(a, int(b), *, c) = a"
s = parse(c, "sys")
print(s[s.index("# Compiled Coconut"):][:2500])
for cell in (0, 1):
    p = os.path.join(d, "last.py"); m = {"__name__": "x", "__file__": p}
    if cell:
        t = ast.parse(s); use_source_line_numbers(t, s, c); register_remapped_code("<last>", s, c); exec(compile(t, "<last>", "exec"), m)
    else:
        open(p, "w").write(s); exec(compile(s, p, "exec"), m)
    try: m["f"]()
    except Exception as e:
        tb = e.__traceback__
        while tb.tb_next is not None: tb = tb.tb_next
        print("CELL" if cell else "FILE", tb.tb_lineno, tb.tb_lasti, tb.tb_frame.f_lasti, tb.tb_frame.f_locals.keys())
        print([(i.offset, i.starts_line) for i in dis.get_instructions(tb.tb_frame.f_code) if i.opname == "RAISE_VARARGS"], list(dis.findlinestarts(tb.tb_frame.f_code))[:80])
        try: print("RESULT", me.get_explanation(e))
        except Exception: traceback.print_exc()
