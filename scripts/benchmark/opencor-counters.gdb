# A separate untimed x86-64 Linux process. Never infer counters from offsets in
# private CVODE memory. An official release may omit the public CVodeGet symbols.
set pagination off
set confirm off
set breakpoint pending on
set disable-randomization off
set print thread-events off
set language c
python
import gdb
import json

class Counters(gdb.Breakpoint):
    def stop(self):
        try:
            mem = int(gdb.parse_and_eval("*(void**)$rdi"))
            if not mem:
                return False
            available = {}
            for name in ("CVodeGetNumSteps", "CVodeGetNumRhsEvals", "CVodeGetNumJacEvals", "CVodeGetNumErrTestFails", "CVodeGetNumLinRhsEvals"):
                try:
                    available[name] = int(gdb.parse_and_eval("(void*)&" + name))
                except gdb.error:
                    pass
            if "CVodeGetNumSteps" not in available:
                print("OpenCOR counters unavailable: library does not expose CVodeGetNumSteps")
                self.enabled = False
                return False
            slot = int(gdb.parse_and_eval("(void*)calloc(1,sizeof(long))"))
            if not slot:
                raise RuntimeError("no debugger scratch allocation")
            try:
                values = {}
                for name, addr in available.items():
                    status = int(gdb.parse_and_eval(f"((int(*)(void*,long*)){addr})((void*){mem},(long*){slot})"))
                    if status == 0:
                        values[name] = int(gdb.parse_and_eval(f"*(long*){slot}"))
            finally:
                gdb.parse_and_eval(f"(void)free((void*){slot})")
            if values.get("CVodeGetNumSteps",0):
                print("OpenCOR first nonempty CVodeFree: " + json.dumps(values,sort_keys=True))
                self.enabled = False
        except (gdb.error,RuntimeError) as err:
            print("OpenCOR counters unavailable: " + str(err))
            self.enabled = False
        return False

Counters("CVodeFree",internal=True)
end
run
