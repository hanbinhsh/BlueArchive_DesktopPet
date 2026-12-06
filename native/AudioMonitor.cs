using System;
using System.Collections.Generic;
using System.Runtime.InteropServices;

internal static class AudioMonitor
{
    private const int ERender = 0;
    private const int DeviceStateActive = 0x00000001;
    private const int ClsCtxAll = 23;
    private const int AudioSessionStateActive = 1;
    private const float PeakThreshold = 0.0005f;
    private static readonly Guid IidAudioSessionManager2 = new Guid("77AA99A0-1BD6-484F-8BC7-2C654C9A9B6F");

    [MTAThread]
    private static int Main()
    {
        IMMDeviceEnumerator enumerator = null;
        try
        {
            enumerator = (IMMDeviceEnumerator)(new MMDeviceEnumeratorComObject());
            string line;
            while ((line = Console.ReadLine()) != null)
            {
                line = line.Trim();
                if (line.Length == 0) continue;
                if (line == "quit") break;
                HashSet<uint> excluded = ParseExcludedPids(line);
                bool active = IsOtherAppPlaying(enumerator, excluded);
                Console.Out.WriteLine(active ? "1" : "0");
                Console.Out.Flush();
            }
            return 0;
        }
        catch (Exception ex)
        {
            Console.Error.WriteLine(ex.Message);
            Console.Error.Flush();
            return 1;
        }
        finally
        {
            SafeRelease(enumerator);
        }
    }

    private static HashSet<uint> ParseExcludedPids(string line)
    {
        var set = new HashSet<uint>();
        string payload = line.StartsWith("check ", StringComparison.Ordinal) ? line.Substring(6) : line;
        foreach (string token in payload.Split(new[] { ',', ' ' }, StringSplitOptions.RemoveEmptyEntries))
        {
            uint pid;
            if (uint.TryParse(token, out pid) && pid > 0) set.Add(pid);
        }
        return set;
    }

    private static bool IsOtherAppPlaying(IMMDeviceEnumerator enumerator, HashSet<uint> excluded)
    {
        IMMDeviceCollection devices = null;
        try
        {
            if (enumerator.EnumAudioEndpoints(ERender, DeviceStateActive, out devices) != 0 || devices == null)
            {
                return false;
            }
            int deviceCount;
            if (devices.GetCount(out deviceCount) != 0 || deviceCount <= 0) return false;
            for (int i = 0; i < deviceCount; i++)
            {
                IMMDevice device = null;
                object managerObj = null;
                IAudioSessionEnumerator sessionEnum = null;
                try
                {
                    if (devices.Item(i, out device) != 0 || device == null) continue;
                    Guid iid = IidAudioSessionManager2;
                    if (device.Activate(ref iid, ClsCtxAll, IntPtr.Zero, out managerObj) != 0 || managerObj == null) continue;
                    var manager = managerObj as IAudioSessionManager2;
                    if (manager == null) continue;
                    if (manager.GetSessionEnumerator(out sessionEnum) != 0 || sessionEnum == null) continue;
                    int sessionCount;
                    if (sessionEnum.GetCount(out sessionCount) != 0 || sessionCount <= 0) continue;
                    for (int s = 0; s < sessionCount; s++)
                    {
                        IAudioSessionControl session = null;
                        try
                        {
                            if (sessionEnum.GetSession(s, out session) != 0 || session == null) continue;
                            int state;
                            if (session.GetState(out state) != 0 || state != AudioSessionStateActive) continue;
                            var session2 = session as IAudioSessionControl2;
                            if (session2 == null) continue;
                            if (session2.IsSystemSoundsSession() == 0) continue;
                            uint pid;
                            if (session2.GetProcessId(out pid) != 0 || pid == 0) continue;
                            if (excluded.Contains(pid)) continue;
                            var vol = session as ISimpleAudioVolume;
                            if (vol != null)
                            {
                                bool muted;
                                float level;
                                if (vol.GetMute(out muted) == 0 && muted) continue;
                                if (vol.GetMasterVolume(out level) == 0 && level <= 0.0001f) continue;
                            }
                            var meter = session as IAudioMeterInformation;
                            if (meter != null)
                            {
                                float peak;
                                if (meter.GetPeakValue(out peak) == 0 && peak > PeakThreshold) return true;
                            }
                        }
                        finally
                        {
                            SafeRelease(session);
                        }
                    }
                }
                finally
                {
                    SafeRelease(sessionEnum);
                    SafeRelease(managerObj);
                    SafeRelease(device);
                }
            }
            return false;
        }
        catch
        {
            return false;
        }
        finally
        {
            SafeRelease(devices);
        }
    }

    private static void SafeRelease(object comObj)
    {
        if (comObj != null && Marshal.IsComObject(comObj))
        {
            try { Marshal.FinalReleaseComObject(comObj); } catch { }
        }
    }

    [ComImport, Guid("BCDE0395-E52F-467C-8E3D-C4579291692E")]
    private class MMDeviceEnumeratorComObject { }

    [ComImport, Guid("A95664D2-9614-4F35-A746-DE8DB63617E6"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    private interface IMMDeviceEnumerator
    {
        [PreserveSig]
        int EnumAudioEndpoints(int dataFlow, int dwStateMask, out IMMDeviceCollection ppDevices);
        [PreserveSig]
        int GetDefaultAudioEndpoint(int dataFlow, int role, out IMMDevice ppEndpoint);
    }

    [ComImport, Guid("0BD7A1BE-7A1A-44DB-8397-CC5392387B5E"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    private interface IMMDeviceCollection
    {
        [PreserveSig]
        int GetCount(out int pcDevices);
        [PreserveSig]
        int Item(int nDevice, out IMMDevice ppDevice);
    }

    [ComImport, Guid("D666063F-1587-4E43-81F1-B948E807363F"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    private interface IMMDevice
    {
        [PreserveSig]
        int Activate(ref Guid iid, int dwClsCtx, IntPtr pActivationParams, [MarshalAs(UnmanagedType.IUnknown)] out object ppInterface);
    }

    [ComImport, Guid("77AA99A0-1BD6-484F-8BC7-2C654C9A9B6F"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    private interface IAudioSessionManager2
    {
        [PreserveSig]
        int GetAudioSessionControl(IntPtr audioSessionGuid, int streamFlags, out IntPtr sessionControl);
        [PreserveSig]
        int GetSimpleAudioVolume(IntPtr audioSessionGuid, int streamFlags, out IntPtr audioVolume);
        [PreserveSig]
        int GetSessionEnumerator(out IAudioSessionEnumerator sessionEnum);
    }

    [ComImport, Guid("E2F5BB11-0570-40CA-ACDD-3AA01277DEE8"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    private interface IAudioSessionEnumerator
    {
        [PreserveSig]
        int GetCount(out int sessionCount);
        [PreserveSig]
        int GetSession(int sessionCount, out IAudioSessionControl session);
    }

    [ComImport, Guid("F4B1A599-7266-4319-A8CA-E70ACB11E8CD"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    private interface IAudioSessionControl
    {
        [PreserveSig]
        int GetState(out int pRetVal);
        [PreserveSig]
        int GetDisplayName([MarshalAs(UnmanagedType.LPWStr)] out string pRetVal);
        [PreserveSig]
        int SetDisplayName([MarshalAs(UnmanagedType.LPWStr)] string value, ref Guid eventContext);
        [PreserveSig]
        int GetIconPath([MarshalAs(UnmanagedType.LPWStr)] out string pRetVal);
        [PreserveSig]
        int SetIconPath([MarshalAs(UnmanagedType.LPWStr)] string value, ref Guid eventContext);
        [PreserveSig]
        int GetGroupingParam(out Guid pRetVal);
        [PreserveSig]
        int SetGroupingParam(ref Guid @override, ref Guid eventContext);
        [PreserveSig]
        int RegisterAudioSessionNotification(IntPtr newNotifications);
        [PreserveSig]
        int UnregisterAudioSessionNotification(IntPtr newNotifications);
    }

    [ComImport, Guid("bfb7ff88-7239-4fc9-8fa2-07c950be9c6d"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    private interface IAudioSessionControl2
    {
        [PreserveSig]
        int GetState(out int pRetVal);
        [PreserveSig]
        int GetDisplayName([MarshalAs(UnmanagedType.LPWStr)] out string pRetVal);
        [PreserveSig]
        int SetDisplayName([MarshalAs(UnmanagedType.LPWStr)] string value, ref Guid eventContext);
        [PreserveSig]
        int GetIconPath([MarshalAs(UnmanagedType.LPWStr)] out string pRetVal);
        [PreserveSig]
        int SetIconPath([MarshalAs(UnmanagedType.LPWStr)] string value, ref Guid eventContext);
        [PreserveSig]
        int GetGroupingParam(out Guid pRetVal);
        [PreserveSig]
        int SetGroupingParam(ref Guid @override, ref Guid eventContext);
        [PreserveSig]
        int RegisterAudioSessionNotification(IntPtr newNotifications);
        [PreserveSig]
        int UnregisterAudioSessionNotification(IntPtr newNotifications);
        [PreserveSig]
        int GetSessionIdentifier([MarshalAs(UnmanagedType.LPWStr)] out string pRetVal);
        [PreserveSig]
        int GetSessionInstanceIdentifier([MarshalAs(UnmanagedType.LPWStr)] out string pRetVal);
        [PreserveSig]
        int GetProcessId(out uint pRetVal);
        [PreserveSig]
        int IsSystemSoundsSession();
        [PreserveSig]
        int SetDuckingPreference(bool optOut);
    }

    [ComImport, Guid("C02216F6-8C67-4B5B-9D00-D008E73E0064"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    private interface IAudioMeterInformation
    {
        [PreserveSig]
        int GetPeakValue(out float pfPeak);
        [PreserveSig]
        int GetMeteringChannelCount(out int pnChannelCount);
        [PreserveSig]
        int GetChannelsPeakValues(int u32ChannelCount, IntPtr afPeakValues);
        [PreserveSig]
        int QueryHardwareSupport(out int pdwHardwareSupportMask);
    }

    [ComImport, Guid("87CE5498-68D6-44E5-9215-6DA47EF883D8"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    private interface ISimpleAudioVolume
    {
        [PreserveSig]
        int SetMasterVolume(float fLevel, ref Guid eventContext);
        [PreserveSig]
        int GetMasterVolume(out float pfLevel);
        [PreserveSig]
        int SetMute(bool bMute, ref Guid eventContext);
        [PreserveSig]
        int GetMute(out bool pbMute);
    }
}
