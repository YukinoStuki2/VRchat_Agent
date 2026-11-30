// Unrelated editor surfaces are inert or fail loudly. Actual connection code is compiled with UNITY_EDITOR.
using System;
using System.Collections.Generic;
using System.Threading.Tasks;
using Newtonsoft.Json.Linq;
namespace UnityEditor {
 public static class SessionState {
  static readonly Dictionary<string,string> values=new();
  public static string GetString(string k,string fallback)=>values.TryGetValue(k,out var v)?v:fallback;
  public static void SetString(string k,string v)=>values[k]=v;
 }
}
namespace Yukino.VRChatAgent {
 internal static class CandidateReload {
  internal static string Status=>""; internal static bool Pending=>false; internal static bool BeforeReload()=>false;
  internal static void Cancel(){} internal static void WindowVisible(bool value){} internal static Task BeginAsync()=>throw new NotSupportedException();
 }
 internal class UnusedGate {
  public void StopAll(string reason){} public JArray LocalPlans()=>new JArray(); public JObject Dispatch(JObject args)=>throw new NotSupportedException();
 }
 internal static class MaterialCandidateSession {public static readonly UnusedGate Gate=new();public static void Draw()=>throw new NotSupportedException();}
 internal static class VisualCaptureSession {public static readonly UnusedGate Gate=new();public static void Draw()=>throw new NotSupportedException(); public static void Stop(string why){} }
 internal static class ScriptCandidateSession {public static bool HasPlans=>false;public static JObject Dispatch(JObject args)=>throw new NotSupportedException();public static void Draw()=>throw new NotSupportedException(); public static void Stop(string why){} }
}
