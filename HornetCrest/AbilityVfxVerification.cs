using System;
using System.Collections;
using System.IO;
using System.Linq;
using HarmonyLib;
using UnityEngine;

namespace HornetCrest;

internal static class AbilityVfxVerification
{
    private static void Capture(string label)
    {
        var source=GameManager.instance.cameraCtrl.GetComponent<Camera>();
        if(source==null) { Plugin.Log("vfx no world camera"); return; }
        var obj=new GameObject("HornetCrest Diagnostic Camera");
        var cam=obj.AddComponent<Camera>();
        cam.CopyFrom(source);
        cam.enabled=false;
        cam.transform.SetPositionAndRotation(source.transform.position,source.transform.rotation);
        cam.clearFlags=CameraClearFlags.SolidColor;
        cam.backgroundColor=new Color(.025f,.027f,.05f);
        cam.rect=new Rect(0,0,1,1);
        Plugin.Log($"vfx capture: {label} camera={source.name} hero={cam.WorldToViewportPoint(HeroController.instance.transform.position)} timeScale={Time.timeScale}");
        var active=RenderTexture.active;
        var rt=RenderTexture.GetTemporary(960,540,24);
        var image=new Texture2D(960,540,TextureFormat.RGB24,false);
        try
        {
            cam.targetTexture=rt; cam.Render(); RenderTexture.active=rt;
            image.ReadPixels(new Rect(0,0,960,540),0,0); image.Apply();
            File.WriteAllBytes(Path.Combine(Plugin.ShotDir,VfxSettings.Mode+"-"+label+".png"),image.EncodeToPNG());
        }
        finally
        {
            cam.targetTexture=null; UnityEngine.Object.Destroy(obj); RenderTexture.active=active;
            RenderTexture.ReleaseTemporary(rt); UnityEngine.Object.Destroy(image);
        }
    }

    internal static IEnumerator Run()
    {
        var hero = HeroController.instance;
        Directory.CreateDirectory(Plugin.ShotDir);
        if (hero == null || !CrestInheritance.Has("Spell") || GameManager.instance.isPaused) yield break;
        var p = PlayerData.instance;
        var silk = p.silk; var health = p.health; var position = hero.transform.position;
        var warrior = hero.warriorState; var reaper = hero.reaperState;
        var controlled = hero.controlReqlinquished;
        var stage = ComboStages.Stage; var progress = ComboStages.Progress;
        var specials = hero.GetComponents<PlayMakerFSM>().First(f => f.FsmName == "Silk Specials");
        void Check(bool ok, string label) { if (!ok) throw new Exception("vfx check failed: " + label); Plugin.Log("vfx PASS " + label); }
        try
        {
            hero.RelinquishControl();
            // Let any player-triggered bind finish before measuring one stacked activation.
            yield return new WaitForSecondsRealtime(1.5f);
            var shapes = hero.GetComponentsInChildren<Collider2D>(true).ToDictionary(c => c, c => c.transform.lossyScale);
            AbilityVfx.PrepareHero(hero);
            Check(shapes.All(pair => pair.Key.transform.lossyScale == pair.Value), "hitbox scales unchanged");
            var mode=VfxSettings.Mode;
            Plugin.Log($"vfx test {mode} cameras="+string.Join(",",Camera.allCameras.Select(c=>c.name)));
            var localized=LocalGlow.Localized; var screens=LocalGlow.ScreenLayers;
            var pulses=CrestPulse.Played;
            var oldRandom=UnityEngine.Random.state;
            try { UnityEngine.Random.InitState(94125); hero.BindCompleted(); }
            finally { UnityEngine.Random.state=oldRandom; }
            var brightness = GameManager.instance.cameraCtrl.GetComponent<BrightnessEffect>();
            float exposure=(float)AccessTools.Field(typeof(BrightnessEffect),"brightnessMultiply").GetValue(brightness);
            Plugin.Log($"vfx exposure {exposure}");
            if(mode!=VisualMode.Original) Check(exposure<=1.001f,"no global brightness increase");
            yield return new WaitForSecondsRealtime(.08f);
            yield return new WaitForEndOfFrame();
            var scopes = UnityEngine.Object.FindObjectsByType<AbilityVfxScope>(FindObjectsSortMode.None).Where(s=>s.Applies).ToArray();
            Check(scopes.Any(s=>s.name=="Inherited Silk Storm"),"silk storm active");
            var visuals=scopes.SelectMany(s=>s.GetComponentsInChildren<SoftAbilityVisual>()).Distinct().ToList();
            var particles=visuals.Select(v=>v.GetComponent<ParticleSystemRenderer>()).Where(r=>r!=null && r.enabled).ToList();
            var glows=visuals.Where(v=>v.Glow?.Active==true).ToList();
            Plugin.Log($"vfx sample {mode} visuals={visuals.Count} particle renderers={particles.Count} glow={glows.Count} local={LocalGlow.Localized-localized} screen={LocalGlow.ScreenLayers-screens} pulse={CrestPulse.Played-pulses}");
            Check(particles.Count>0 && particles.All(r=>!r.forceRenderingOff),"particle systems visible");
            if(mode!=VisualMode.Low)
            {
                Check(visuals.All(v=>!v.LowApplied),"no legacy dimming");
                Check(particles.All(r=>!r.sharedMaterial.name.EndsWith("(Instance)")),"particle material is not cloned for dimming");
            }
            else Check(visuals.Any(v=>v.LowApplied),"legacy caps active");
            if(mode==VisualMode.Soft)
            {
                Check(glows.Count>0,"localized glow");
                Check(LocalGlow.ScreenLayers>screens,"screen blend");
                Check(glows.All(v=>{var r=v.GetComponent<SpriteRenderer>(); var size=r.sprite.bounds.size; return Mathf.Abs(size.x*v.transform.lossyScale.x)<=v.Glow!.Diameter+.05f && Mathf.Abs(size.y*v.transform.lossyScale.y)<=v.Glow.Diameter+.05f;}),"optical spread is bounded");
                Check(glows.All(v=>v.transform.childCount==0&&v.GetComponent<Collider2D>()==null),"no physics nodes resized");
                var blooms=glows.Where(v=>v.name=="Shaman Rune Camera Bloom").ToList();
                Check(blooms.Count>0 && blooms.All(v=>v.Glow!.IsRadial && v.transform.localPosition.x==0f && v.transform.localPosition.y==0f),"rune bloom uses feathered disc at its parent");
                foreach(var v in glows)Plugin.Log($"vfx glow {v.name} size={v.GetComponent<SpriteRenderer>().bounds.size}");
            }
            else Check(glows.Count==0,"no soft glow overrides");
            Capture("bind1");
            yield return new WaitForSecondsRealtime(.07f);
            yield return new WaitForEndOfFrame();
            Capture("bind2");
            if(mode!=VisualMode.Original)
            {
                VfxSettings.Preview(VisualMode.Original);
                yield return null; yield return new WaitForEndOfFrame();
                Check(visuals.Where(v=>v!=null).All(v=>!v.LowApplied && v.Glow?.Active!=true),"switch restores native renderers");
                Check(visuals.Where(v=>v!=null && v.name=="Shaman Rune Camera Bloom").All(v=>v.GetComponent<SpriteRenderer>().sprite!=GlowDisc.Sprite),"native bloom texture restored");
                VfxSettings.Preview(null);
            }
            Check(ComboStages.Stage == stage, "binding does not grow combo HUD");
            yield return new WaitForSecondsRealtime(1f);
            pulses=CrestPulse.Played; var flashes = AbilityVfx.MutedFlashes;
            Check(InheritedSpellEffects.TryDash(hero), "native silk dash starts");
            yield return new WaitForSecondsRealtime(.16f);
            yield return new WaitForEndOfFrame(); Capture("dash");
            yield return new WaitForSecondsRealtime(1.3f);
            Check((AbilityVfx.MutedFlashes>flashes)==(mode!=VisualMode.Original),"dash flash policy");
            Check((CrestPulse.Played>pulses)==(mode==VisualMode.Soft),"local dash pulse policy");
            Check(specials.ActiveStateName == "Idle", "silk dash finishes normally");
            Plugin.Log($"vfx verification completed: mutedFlashes={AbilityVfx.MutedFlashes} softenedSpawns={AbilityVfx.SoftenedSpawns}");
        }
        finally
        {
            VfxSettings.Preview(null);
            p.silk = silk; p.health = health; hero.transform.position = position;
            DiagnosticState.Restore(hero, warrior, reaper);
            specials.SendEvent("CANCEL");
            if (!controlled) hero.RegainControl();
            hero.StartAnimationControl(); hero.AffectedByGravity(true);
            ComboStages.RestoreDiagnosticState(stage, progress);
            GameCameras.instance.silkSpool.RefreshSilk();
        }
    }
}
