// Test-only immediate-mode recorder. No UI input unless the driver targets a visible, enabled control.
using System;
using System.Collections.Generic;
using System.Linq;
using UnityEngine;

internal static class Ui {
    internal sealed class Row {
        internal string Kind, Text, Value; internal int Depth; internal bool Enabled;
    }
    internal static readonly List<Row> Rows = new();
    internal static readonly Stack<string> Groups = new();
    internal static readonly Stack<bool> WasEnabled = new();
    internal static int? Tab; internal static string Click; internal static int Scrolls;
    internal static void Frame(int? tab, string click) {
        Rows.Clear(); Scrolls = 0; Tab = tab; Click = click;
        if (Groups.Count != 0 || WasEnabled.Count != 0) throw new Exception("unbalanced previous frame");
    }
    internal static void Add(string kind, string text, string value="") => Rows.Add(new Row {
        Kind=kind, Text=text, Value=value, Depth=Groups.Count(s=>s=="scroll"), Enabled=GUI.enabled });
    internal static bool Hit(string text) { if (!GUI.enabled || Click!=text) return false; Click=null; return true; }
    internal static void End(string kind) { if (Groups.Count==0 || Groups.Pop()!=kind) throw new Exception("unbalanced "+kind); }
}
namespace UnityEngine {
    public struct Vector2 { public static Vector2 zero => default; }
    public class GUIStyle {}
    public class GUILayoutOption {}
    public static class GUI { public static bool enabled=true; public static void FocusControl(string name){} }
    public static class GUILayout {
        public static GUILayoutOption Height(float size)=>new(); public static GUILayoutOption Width(float size)=>new();
        public static void Space(float size){} public static void FlexibleSpace(){}
        public static bool Button(string text, params GUILayoutOption[] options){ Ui.Add("button",text); return Ui.Hit(text); }
        public static int Toolbar(int selected, string[] texts, params GUILayoutOption[] options){
            int next=GUI.enabled && Ui.Tab.HasValue ? Ui.Tab.Value : selected; Ui.Tab=null;
            if(next<0 || next>=texts.Length) throw new Exception("toolbar index out of bounds");
            Ui.Add("toolbar",string.Join("|",texts),next.ToString()); return next;
        }
    }
}
namespace UnityEditor {
    public class MenuItemAttribute:Attribute { public MenuItemAttribute(string s){} }
    public class EditorWindow { public static T GetWindow<T>(string title) where T:new()=>new T(); public void Repaint(){} }
    public enum MessageType { None, Info, Warning, Error }
    public static class EditorStyles { public static readonly GUIStyle boldLabel=new(), wordWrappedLabel=new(), helpBox=new(), miniLabel=new(), label=new(); }
    public static class EditorGUI {
        public static int indentLevel;
        public static void BeginDisabledGroup(bool off){ Ui.WasEnabled.Push(GUI.enabled); GUI.enabled &= !off; }
        public static void EndDisabledGroup(){ GUI.enabled=Ui.WasEnabled.Pop(); }
    }
    public static class EditorGUILayout {
        public static void HelpBox(string text,MessageType t)=>Ui.Add("help",text);
        public static void LabelField(string label, params GUILayoutOption[] o)=>Ui.Add("label",label);
        public static void LabelField(string label,string value,params GUILayoutOption[] o)=>Ui.Add("label",label,value);
        public static void LabelField(string label,GUIStyle style,params GUILayoutOption[] o)=>Ui.Add("label",label);
        public static void LabelField(string label,string value,GUIStyle style,params GUILayoutOption[] o)=>Ui.Add("label",label,value);
        public static bool ToggleLeft(string text,bool value,params GUILayoutOption[] o){ Ui.Add("toggle",text,value.ToString()); return Ui.Hit(text)?!value:value; }
        public static bool Foldout(bool open,string text,bool toggleOnLabelClick=false){ Ui.Add("fold",text,open.ToString()); return Ui.Hit(text)?!open:open; }
        public static string TextField(string label,string v,params GUILayoutOption[] o){ Ui.Add("text",label,v); return v; }
        public static int IntField(string label,int v,params GUILayoutOption[] o){ Ui.Add("int",label,v.ToString()); return v; }
        public static void Space(){} public static void Space(float n){}
        public static Vector2 BeginScrollView(Vector2 v,params GUILayoutOption[] o){ Ui.Scrolls++; Ui.Groups.Push("scroll");return v; }
        public static void EndScrollView()=>Ui.End("scroll");
        public static void BeginVertical(params GUILayoutOption[] o)=>Ui.Groups.Push("vertical");
        public static void BeginVertical(GUIStyle s,params GUILayoutOption[] o)=>Ui.Groups.Push("vertical");
        public static void EndVertical()=>Ui.End("vertical");
        public static void BeginHorizontal(params GUILayoutOption[] o)=>Ui.Groups.Push("horizontal");
        public static void EndHorizontal()=>Ui.End("horizontal");
    }
}
