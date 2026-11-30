using System;
using System.IO;
using System.Threading.Tasks;
using Yukino.VRChatAgent;

// Real OS process starts; the Python children are credential-free, synthetic peers.
static class OwnerStart {
    static async Task Main(string[] args) {
        // Synthetic CI only: expose exception type/origin, never messages, paths or arguments.
        AppDomain.CurrentDomain.FirstChanceException += (_, evt) => {
            var ex = evt.Exception;
            var site = ex.TargetSite;
            Console.Error.WriteLine("TRACE " + ex.GetType().Name + " " + site?.DeclaringType?.Name + "." + site?.Name + " " + (ex is System.ComponentModel.Win32Exception w ? w.NativeErrorCode : 0));
        };
        foreach (string mode in new[]{"no-child", "no-receipt", "clean"}) {
            Console.Error.WriteLine("CASE " + mode);
            File.WriteAllText("mode",mode);
            using var owner=new EditorOwnerProcess();
            if (await owner.StartAsync(args[0],Path.GetFullPath("editor_owner.py"),"fixture",
                (url,token,pin)=>throw new Exception("unexpected binding"),()=>Task.CompletedTask)) throw new Exception("unexpected admission");
            Console.Error.WriteLine($"STATE {mode} pid={(owner.OwnerPid>0 ? 1 : 0)} cleanup={(owner.CleanupComplete ? 1 : 0)}");
            if ((owner.OwnerPid==0)!=(mode=="no-child") || owner.CleanupComplete!=(mode!="no-receipt")) throw new Exception("incorrect cleanup: "+mode);
            Console.WriteLine("PASS "+mode);
        }
    }
}
