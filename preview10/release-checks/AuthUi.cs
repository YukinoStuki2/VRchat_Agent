// Test inputs for the reused IMGUI adapter. No Unity, dialogs or real SSH files.
using System;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Threading;
using UnityEditor.PackageManager;
using Yukino.VRChatAgent;

internal static class AuthUi {
    static string mode, python;
    static readonly string identity = Path.GetFullPath("synthetic files/身份 fixture");
    static readonly string trust = Path.GetFullPath("synthetic files/known hosts");
    internal static string Input(string label, string current) {
        switch (label) {
            case "Hermes管理机SSH主机": return "example.invalid";
            case "受限SSH用户名": return "fixture";
            case "本机Python 3.11绝对路径": return python;
            case "专用SSH身份文件（绝对路径，可选）": return mode == "both" || mode == "identity" ? identity : current;
            case "专用主机指纹文件（绝对路径，可选）": return mode == "both" || mode == "trust" ? trust : current;
            default: return current;
        }
    }
    public static void Main(string[] args) {
        mode = args[0]; python = args[1];
        PackageInfo.TestRoot = Environment.CurrentDirectory;
        var window = new CandidateWindow();
        var draw = typeof(CandidateWindow).GetMethod("OnGUI", BindingFlags.NonPublic | BindingFlags.Instance);
        foreach (var click in new[]{"Hermes · 在指定聊天里使用", "高级连接选项", "开发测试：改用本机Python（不属于便携交付）", "启动本地受控连接"}) {
            Ui.Frame(null, click); draw.Invoke(window, null);
            if (Ui.Click != null) throw new Exception("connection control missing or disabled: " + click);
        }
        var wait = Stopwatch.StartNew();
        while (!CandidateSession.CanStartLocalOwner && wait.Elapsed < TimeSpan.FromSeconds(15)) Thread.Sleep(20);
        if (!CandidateSession.CanStartLocalOwner || !File.Exists("Runtime~/launcher/parsed.json"))
            throw new Exception("owner parser/cleanup not reached: " + CandidateSession.FirstError);
    }
}
