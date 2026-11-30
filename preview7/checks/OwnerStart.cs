using System;
using System.IO;
using System.Threading.Tasks;
using Yukino.VRChatAgent;

// Real OS process starts; the Python children are credential-free, synthetic peers.
static class OwnerStart {
    static async Task Main(string[] args) {
        foreach (string mode in new[]{"no-child", "no-receipt", "clean"}) {
            File.WriteAllText("mode",mode);
            using var owner=new EditorOwnerProcess();
            if (await owner.StartAsync(args[0],Path.GetFullPath("editor_owner.py"),"fixture",
                (url,token,pin)=>throw new Exception("unexpected binding"),()=>Task.CompletedTask)) throw new Exception("unexpected admission");
            if ((owner.OwnerPid==0)!=(mode=="no-child") || owner.CleanupComplete!=(mode!="no-receipt")) throw new Exception("incorrect cleanup: "+mode);
            Console.WriteLine("PASS "+mode);
        }
    }
}
