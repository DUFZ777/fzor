"""Windows opt-in CPU/RAM hard limits via native Job Objects. No third-party worker code."""
import ctypes as C
from ctypes import wintypes as W
import os


def cpu_rate(percent, logical):
    if type(percent) is not int or not 1<=percent<=10 or type(logical) is not int or not 1<=logical<=64:
        raise ValueError('Windows pilot requires 1–10% consent and 1–64 logical CPUs')
    return min(percent*100,10000//logical) # hundredths of total machine CPU percent

def modern_cpu_rate(percent,logical,slots):
    if type(percent) is not int or not 1<=percent<=100 or type(logical) is not int or not 1<=logical<=64 or type(slots) is not int or not 1<=slots<=min(16,logical):
        raise ValueError('invalid Windows resource consent')
    rate=min(percent*100,slots*10000//logical)
    if slots!=(rate*logical+9999)//10000:
        raise ValueError('slot count must match CPU ceiling rounded up')
    return rate

class Cpu(C.Structure):
    _fields_=[('ControlFlags',W.DWORD),('CpuRate',W.DWORD)]
class Basic(C.Structure):
    _fields_=[('PerProcessUserTimeLimit',C.c_int64),('PerJobUserTimeLimit',C.c_int64),('LimitFlags',W.DWORD),('MinimumWorkingSetSize',C.c_size_t),('MaximumWorkingSetSize',C.c_size_t),('ActiveProcessLimit',W.DWORD),('Affinity',C.c_size_t),('PriorityClass',W.DWORD),('SchedulingClass',W.DWORD)]
class Io(C.Structure):
    _fields_=[(x,C.c_uint64) for x in ('ReadOperationCount','WriteOperationCount','OtherOperationCount','ReadTransferCount','WriteTransferCount','OtherTransferCount')]
class Limits(C.Structure):
    _fields_=[('BasicLimitInformation',Basic),('IoInfo',Io),('ProcessMemoryLimit',C.c_size_t),('JobMemoryLimit',C.c_size_t),('PeakProcessMemoryUsed',C.c_size_t),('PeakJobMemoryUsed',C.c_size_t)]
class Power(C.Structure):
    _fields_=[('ACLineStatus',C.c_ubyte),('BatteryFlag',C.c_ubyte),('BatteryLifePercent',C.c_ubyte),('SystemStatusFlag',C.c_ubyte),('BatteryLifeTime',W.DWORD),('BatteryFullLifeTime',W.DWORD)]

class WindowsGuard:
    def __init__(self,percent,slots=1,memory_mib=256,modern=False):
        if os.name!='nt': raise ValueError('Windows only')
        k=C.WinDLL('kernel32',use_last_error=True); self.k=k
        def bind(name,restype,*args):
            f=getattr(k,name); f.restype=restype; f.argtypes=args
        bind('GetActiveProcessorCount',W.DWORD,W.WORD)
        bind('CreateJobObjectW',W.HANDLE,C.c_void_p,W.LPCWSTR)
        bind('SetInformationJobObject',W.BOOL,W.HANDLE,C.c_int,C.c_void_p,W.DWORD)
        bind('QueryInformationJobObject',W.BOOL,W.HANDLE,C.c_int,C.c_void_p,W.DWORD,C.c_void_p)
        bind('GetCurrentProcess',W.HANDLE)
        bind('AssignProcessToJobObject',W.BOOL,W.HANDLE,W.HANDLE)
        bind('IsProcessInJob',W.BOOL,W.HANDLE,W.HANDLE,C.POINTER(W.BOOL))
        bind('SetPriorityClass',W.BOOL,W.HANDLE,W.DWORD)
        bind('GetSystemPowerStatus',W.BOOL,C.POINTER(Power))
        bind('CloseHandle',W.BOOL,W.HANDLE)
        self.logical=int(k.GetActiveProcessorCount(0xffff)); self.modern=modern
        if modern and (type(memory_mib) is not int or not 128<=memory_mib<=65536): raise ValueError('invalid memory consent')
        if not modern and (slots!=1 or memory_mib!=256): raise ValueError('legacy limits')
        self.rate=modern_cpu_rate(percent,self.logical,slots) if modern else cpu_rate(percent,self.logical)
        self.slots=slots; self.memory=memory_mib*1024*1024; self.processes=slots+7
        self.power_check()
        self.h=k.CreateJobObjectW(None,None)
        if not self.h: raise C.WinError(C.get_last_error())
        try:
            lim=Limits(); lim.BasicLimitInformation.LimitFlags=0x2000|0x200|0x8 # kill on close, job memory, process count
            lim.BasicLimitInformation.ActiveProcessLimit=self.processes; lim.JobMemoryLimit=self.memory
            self.check(k.SetInformationJobObject(self.h,9,C.byref(lim),C.sizeof(lim)))
            cpu=Cpu(1|4,self.rate) # enable | HARD_CAP
            self.check(k.SetInformationJobObject(self.h,15,C.byref(cpu),C.sizeof(cpu)))
            self.check(k.SetPriorityClass(k.GetCurrentProcess(),0x4000)) # below normal
            self.check(k.AssignProcessToJobObject(self.h,k.GetCurrentProcess()))
        except BaseException:
            k.CloseHandle(self.h); raise
        # Keep the non-inheritable handle open until process exit. Children inherit job membership.
        self.verify()
    @staticmethod
    def check(value):
        if not value: raise C.WinError(C.get_last_error())
    def power_check(self):
        p=Power(); self.check(self.k.GetSystemPowerStatus(C.byref(p)))
        if p.ACLineStatus!=1: raise ValueError('AC power unavailable or unknown; stop worker')
    def verify(self):
        self.power_check(); k=self.k; member=W.BOOL()
        self.check(k.IsProcessInJob(k.GetCurrentProcess(),self.h,C.byref(member)))
        cpu=Cpu(); self.check(k.QueryInformationJobObject(self.h,15,C.byref(cpu),C.sizeof(cpu),None))
        lim=Limits(); self.check(k.QueryInformationJobObject(self.h,9,C.byref(lim),C.sizeof(lim),None))
        if not member.value or cpu.ControlFlags!=5 or not 0<cpu.CpuRate<=self.rate or lim.BasicLimitInformation.LimitFlags&0x2208!=0x2208 or not 0<lim.JobMemoryLimit<=self.memory or not 0<lim.BasicLimitInformation.ActiveProcessLimit<=self.processes:
            raise ValueError('Windows job limit verification failed')
        cap=cpu.CpuRate*self.logical//10
        return {'logical_cpus':self.logical,'cpu_millicores':cap,**({'slots':self.slots,'memory_mib':lim.JobMemoryLimit//1024**2} if self.modern else {})}
