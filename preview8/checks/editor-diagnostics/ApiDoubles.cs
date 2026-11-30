using System.Threading;
using System.Threading.Tasks;
// Explicit Unity API doubles: compiling these is NOT compiling inside Unity.
using System;
using System.Collections.Generic;
using Newtonsoft.Json.Linq;
namespace UnityEngine {
#if SOURCE_NATIVE_TESTS
 public class Material:Object{} public class Shader:Object{} public class SkinnedMeshRenderer:Component{}
 public struct Vector3{} public struct Quaternion{} public struct Color{}
#endif
 public class AnimationClip:Object {public float length,frameRate;public string wrapMode="Loop";}
 public static class Resources {public static Object[] Items=Array.Empty<Object>();public static T[] FindObjectsOfTypeAll<T>() where T:Object=>System.Linq.Enumerable.ToArray(System.Linq.Enumerable.OfType<T>(Items));}
 public class RuntimeAnimatorController:Object {public AnimationClip[] animationClips=Array.Empty<AnimationClip>();}
 public class Animator:Component {public int parameterCount,layerCount;public RuntimeAnimatorController runtimeAnimatorController;}

 public class Object { public static void DestroyImmediate(Object o)=>throw new Exception("unexpected_destroy"); public bool Persistent; public string name, Json = "fixture-memory"; public int GetInstanceID() => 1; }
 public class Component : Object {}
 public class Transform : Component,System.Collections.IEnumerable {public int childCount;
  public GameObject gameObject;public Transform parent;
  public Transform GetChild(int i)=>throw new Exception("no_child_in_fixture");
  public System.Collections.IEnumerator GetEnumerator()=>Array.Empty<Transform>().GetEnumerator();
#if SOURCE_NATIVE_TESTS
  public static int MetadataGetterCalls; public static int MetadataOnly {get{MetadataGetterCalls++;return 1;}}
  public void Translate(float x,float y,float z) {throw new Exception("metadata called method");}
#endif
 }
 public class GameObject : Object { public bool activeSelf=true; public GameObject(){transform.gameObject=this;} public UnityEngine.SceneManagement.Scene scene; public Transform transform=new Transform(); public Component[] Components=Array.Empty<Component>(); public T[] GetComponents<T>() where T:Component=>Array.ConvertAll(Components,x=>(T)x); }
 public static class Application { public static string dataPath; public static string unityVersion="fixture-2022.3"; }
}
namespace UnityEngine.SceneManagement {
 public struct Scene {
  public int Id; public bool isLoaded; public bool IsValid()=>Id!=0;
  public static bool operator==(Scene a,Scene b)=>a.Id==b.Id;
  public static bool operator!=(Scene a,Scene b)=>a.Id!=b.Id;
  public override bool Equals(object other)=>other is Scene scene && this==scene;
  public override int GetHashCode()=>Id;
 }
}
namespace UnityEditor.SceneManagement {
 public static class EditorSceneManager {public static UnityEngine.SceneManagement.Scene Current=new UnityEngine.SceneManagement.Scene{Id=1,isLoaded=true};public static UnityEngine.SceneManagement.Scene GetActiveScene()=>Current;}
 public class PrefabStage {public UnityEngine.SceneManagement.Scene scene;}
 public static class PrefabStageUtility {public static PrefabStage Current;public static PrefabStage GetCurrentPrefabStage()=>Current;}
}
namespace UnityEditor {
 [AttributeUsage(AttributeTargets.Class)] public class InitializeOnLoadAttribute : Attribute {}
 public enum PlayModeStateChange { EnteredEditMode, ExitingEditMode }
 public static class EditorApplication {
  public static bool isCompiling, isUpdating, isPlayingOrWillChangePlaymode; public static double timeSinceStartup = 100;
  public static event Action update, quitting; public static event Action<PlayModeStateChange> playModeStateChanged;
  public static int Updates=>update?.GetInvocationList().Length??0;public static int Quits=>quitting?.GetInvocationList().Length??0;
  public static void Tick() => update?.Invoke(); public static void Quit() => quitting?.Invoke(); public static void Play() => playModeStateChanged?.Invoke(PlayModeStateChange.ExitingEditMode);
 }
 public static class AssemblyReloadEvents { public static event Action beforeAssemblyReload;public static int Count=>beforeAssemblyReload?.GetInvocationList().Length??0; public static void Reload() => beforeAssemblyReload?.Invoke(); }
 public enum ImportAssetOptions { ForceSynchronousImport }
 public static partial class AssetDatabase {
  public static UnityEngine.Object Asset = new UnityEngine.Object();
  public static string ClipPath;
  public static string GetAssetPath(UnityEngine.Object o)=>ReferenceEquals(o,Asset)?ClipPath:"";
  public static Type GetMainAssetTypeAtPath(string path)=>path==ClipPath?Asset.GetType():null;
  public static bool IsMainAsset(UnityEngine.Object o)=>ReferenceEquals(o,Asset);
  public static T LoadAssetAtPath<T>(string path) where T:UnityEngine.Object=>path==ClipPath?Asset as T:null;
  public static int SourceReads; public static int RefreshCalls; public static void Refresh(ImportAssetOptions x) { RefreshCalls++; throw new Exception("unexpected refresh"); }
  public static string AssetPathToGUID(string path){SourceReads++;
#if PLUGIN_NATIVE_ASSETS
   return path==ClipPath?new string('a',32):"";
#else
   return "fixture-guid";
#endif
  }
  public static string GetAssetDependencyHash(string path) => "fixture-dependency-hash";
  public static UnityEngine.Object[] LoadAllAssetsAtPath(string path) => new[] { Asset };
 }
 public static class EditorUtility {public static int GetDirtyCount(UnityEngine.Object o)=>0;public static bool IsDirty(UnityEngine.Object o)=>false; public static bool IsPersistent(UnityEngine.Object obj)=>obj.Persistent;}
 public static class EditorJsonUtility { public static string ToJson(UnityEngine.Object obj) => obj.Json; }
}
namespace MCPForUnity.Editor.Helpers {
 public static class GameObjectLookup {public static UnityEngine.Object Fixture;public static UnityEngine.Object ResolveInstanceID(int id)=>Fixture;}
}
namespace MCPForUnity.Editor.Tools {
 [AttributeUsage(AttributeTargets.Class)] public class McpForUnityToolAttribute : Attribute {
  public string Description {get;set;} public bool AutoRegister {get;set;} public string Group {get;set;}
  public McpForUnityToolAttribute(string name){}
 }
 public static class CommandRegistry {
  // Same shape as pinned ManageMaterial.GetMaterialInfo's empty property list.
  // Unknown {fixture_only:true} remains a denial regression in UF008; it is not
  // a native successful response. AdapterCases assertions remain unchanged.
  public static int Calls; public static Func<string,JObject,object> Implementation = (c,p) => new MCPForUnity.Editor.Helpers.SuccessResponse("fixture-native",
      new { material="fixture material", shader="fixture shader", properties=new object[0] });
  public static Func<JObject,object> GetHandler(string command) => p => { Calls++; return Implementation(command,p); };
 }
}

namespace MCPForUnity.Editor.Tools.Animation {
 public static class ManageAnimation {
  public static int Calls;public static bool WrongName;
  public static object HandleCommand(JObject args){
#if SOURCE_NATIVE_TESTS
   if((string)args["action"]=="clip_get_info"){Calls++;return MCPForUnity.Editor.Tools.Animation.ClipCreate.GetInfo(args);}
#endif
   Calls++;if((string)args["action"]=="animator_get_parameter")return new {success=true,data=(object)new {name=WrongName?"wrong":"Speed",type="Float",value=0.5f}};
   return new {success=true,data=(object)new {gameObject=WrongName?"wrong":"Avatar",enabled=true,speed=1,hasController=false,controllerName=(string)null,applyRootMotion=false,updateMode="Normal",cullingMode="AlwaysAnimate",parameterCount=0,layerCount=0,parameters=new object[0],layers=new object[0],clips=new object[0]}};
  }
 }
}
namespace MCPForUnity.Editor.Resources.Scene {
 public static class ResourceFixture {
  public static int Calls;
  public static object Read(string command,JObject args){
   Calls++;if(command=="get_gameobject_components")return new {success=true,data=(object)new {gameObjectID=123,gameObjectName="fixture",components=new object[0],cursor=0,pageSize=2,nextCursor=(int?)null,totalCount=0,hasMore=false,includeProperties=false}};
   var vector=new {x=0,y=0,z=0};return new {success=true,data=(object)new {instanceID=123,name="fixture",tag="Untagged",layer=0,layerName="Default",active=true,activeInHierarchy=true,isStatic=false,
    transform=new {position=vector,localPosition=vector,rotation=vector,localRotation=vector,scale=vector,lossyScale=vector},parent=(int?)null,children=new int[0],componentTypes=new[]{"Transform"},path="fixture"}};
  }
 }
 public static class GameObjectResource {public static object HandleCommand(JObject args)=>ResourceFixture.Read("get_gameobject",args);}
 public static class GameObjectComponentsResource {public static object HandleCommand(JObject args)=>ResourceFixture.Read("get_gameobject_components",args);}
}
namespace UnityEditor.PackageManager {
 public sealed class PackageInfo {
  public static string TestRoot;
  public string resolvedPath;
  public static PackageInfo FindForAssembly(System.Reflection.Assembly a) => TestRoot == null ? null : new PackageInfo {resolvedPath=TestRoot};
 }
}
namespace UnityEditor { public static class EditorPrefs { public static int Reads; public static string GetString(string k,string d){Reads++;return d;} } }
namespace MCPForUnity.Editor.Constants { public static class EditorPrefKeys { public const string ApiKey="fixture"; } public static class AuthConstants {public const string ApiKeyHeader="X-API-Key";} }
namespace MCPForUnity.Editor.Helpers {
 public static class McpLog { public static void Error(string x){Console.Error.WriteLine(x);} public static void Warn(string x){Console.Error.WriteLine(x);} public static void Debug(string x){Console.Error.WriteLine(x);} public static void Info(string x,bool y){Console.Error.WriteLine(x);} }
 internal static class ProjectIdentityUtility {public static int Writes; public static string GetProjectName()=>"fixture"; public static string GetProjectHash()=>"fixture-project"; public static void SetSessionId(string x){Writes++;}}
 internal static class HttpEndpointUtility {public static int Reads; public static bool IsRemoteScope(){Reads++;return false;}public static bool IsCurrentRemoteUrlAllowed(out string error){error=null;return false;}public static string GetBaseUrl(){Reads++;return "http://127.0.0.1:1";} }
}
namespace MCPForUnity.Editor.Services.Transport {
 internal static class TransportCommandDispatcher {
  public static int GlobalCalls,MainCalls;
  public static Task<T> RunOnMainThreadAsync<T>(Func<T> fn,CancellationToken token){token.ThrowIfCancellationRequested();MainCalls++;return Task.FromResult(fn());}
  public static Task<string> ExecuteCommandJsonAsync(string json,CancellationToken token){GlobalCalls++;return Task.FromResult("{}");}
 }
}

// Test-only public counters; not present in the materialized package.
public static class OwnedFixtureObservation {
 public static int GlobalCalls=>MCPForUnity.Editor.Services.Transport.TransportCommandDispatcher.GlobalCalls;
 public static int MainCalls=>MCPForUnity.Editor.Services.Transport.TransportCommandDispatcher.MainCalls;
 public static int ProjectWrites=>MCPForUnity.Editor.Helpers.ProjectIdentityUtility.Writes;
 public static int EndpointReads=>MCPForUnity.Editor.Helpers.HttpEndpointUtility.Reads;
}
namespace UnityEngine { public class Material:Object {} }
namespace UnityEditor.Animations { public class AnimatorController:UnityEngine.Object {} public class AnimatorState:UnityEngine.Object {} public class AnimatorStateMachine:UnityEngine.Object {} public class AnimatorTransition:UnityEngine.Object {} public class AnimatorStateTransition:UnityEngine.Object {} public class BlendTree:UnityEngine.Object {} }
namespace MCPForUnity.Editor.Tools {
 public class ManageScene { public static object HandleCommand(JObject o)=>throw new NotSupportedException(); }
 public class ManageMaterial { public static object HandleCommand(JObject o)=>throw new NotSupportedException(); }
 public class FindGameObjects { public static object HandleCommand(JObject o)=>throw new NotSupportedException(); }
 public class ReadConsole { public static object HandleCommand(JObject o)=>throw new NotSupportedException(); }
}
