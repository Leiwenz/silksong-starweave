using System;
using System.Collections;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text;
using UnityEngine;

namespace HornetCrest;

/// <summary>
/// Reconnaissance for the "HUD_frame_Evolve" outer frame (the rings that open around the silk
/// spool when the Silk Mother's execution sequence plays). Everything here is read-only: it walks
/// the loaded object graph and writes what it finds to dump\evolve-probe.txt so the actual hook
/// point can be picked from evidence instead of guesswork.
/// </summary>
internal static class EvolveProbe
{
    public static void Run()
    {
        var sb = new StringBuilder();
        sb.AppendLine($"evolve probe at {DateTime.Now:yyyy-MM-dd HH:mm:ss}");
        sb.AppendLine();

        DumpObjectsNamedEvolve(sb);
        DumpAnimators(sb);
        DumpClips(sb);
        DumpControllers(sb);
        DumpHudObjects(sb);
        DumpEvolvedTree(sb);
        DumpEvolveClipBindings(sb);

        var path = Path.Combine(Plugin.DumpDir, "evolve-probe.txt");
        Directory.CreateDirectory(Plugin.DumpDir);
        File.WriteAllText(path, sb.ToString(), new UTF8Encoding(false));

        Plugin.Log($"evolve probe -> {path} ({sb.Length} chars)");
    }

    /// <summary>Any loaded GameObject whose name mentions Evolve, with its parent chain.</summary>
    private static void DumpObjectsNamedEvolve(StringBuilder sb)
    {
        sb.AppendLine("=== GAMEOBJECTS NAMED *EVOLVE* (loaded, incl. inactive assets) ===");
        SafeEach(sb, () => Resources.FindObjectsOfTypeAll<GameObject>()
            .Where(g => g != null && g.name.IndexOf("Evolve", StringComparison.OrdinalIgnoreCase) >= 0)
            .OrderBy(g => PathOf(g))
            .Select(g => $"  {PathOf(g)} scene={(g.scene.IsValid() ? g.scene.name : "<asset>")} " +
                         $"active={g.activeInHierarchy} comps=[{Components(g)}]"));

        sb.AppendLine("=== COMPONENTS NAMED *EVOLVE* ===");
        SafeEach(sb, () => Resources.FindObjectsOfTypeAll<Component>()
            .Where(c => c != null && c.name.IndexOf("Evolve", StringComparison.OrdinalIgnoreCase) >= 0)
            .Where(c => c.GetType() != typeof(GameObject))
            .OrderBy(c => c.GetType().Name)
            .Select(c => $"  {c.GetType().Name} '{c.name}' on {PathOf(c.gameObject)}"));

        sb.AppendLine("=== SPRITES NAMED *EVOLVE* (grouped by prefix) ===");
        SafeEach(sb, () => Resources.FindObjectsOfTypeAll<Sprite>()
            .Where(s => s != null && s.name.IndexOf("Evolve", StringComparison.OrdinalIgnoreCase) >= 0)
            .GroupBy(s => s.name.TrimEnd('0', '1', '2', '3', '4', '5', '6', '7', '8', '9'))
            .OrderBy(gr => gr.Key)
            .Select(gr => $"  {gr.Key} x{gr.Count()} tex={(gr.First().texture == null ? "<null>" : gr.First().texture.name)}"));

        sb.AppendLine("=== ANIMATIONCLIP ASSETS NAMED *EVOLVE* ===");
        SafeEach(sb, () => Resources.FindObjectsOfTypeAll<AnimationClip>()
            .Where(c => c != null && c.name.IndexOf("Evolve", StringComparison.OrdinalIgnoreCase) >= 0)
            .OrderBy(c => c.name)
            .Select(c => $"  clip '{c.name}' len={c.length:0.###}s legacy={c.legacy} wrap={c.wrapMode} events={c.events.Length}"));

        sb.AppendLine();
    }

    /// <summary>Every Animator on a live scene object, with its controller and current states.</summary>
    private static void DumpAnimators(StringBuilder sb)
    {
        sb.AppendLine("=== LIVE ANIMATORS (scene objects) ===");
        SafeEach(sb, () => UnityEngine.Object.FindObjectsOfType<Animator>(true)
            .Where(a => a != null && a.gameObject.scene.IsValid())
            .OrderBy(a => PathOf(a.gameObject))
            .Select(a => $"  {PathOf(a.gameObject)} active={a.gameObject.activeInHierarchy} " +
                         $"ctrl={(a.runtimeAnimatorController == null ? "<null>" : a.runtimeAnimatorController.name)} " +
                         $"layers={a.layerCount} speed={a.speed}" +
                         (a.runtimeAnimatorController == null || a.layerCount == 0
                             ? string.Empty
                             : $" curState={a.GetCurrentAnimatorStateInfo(0).fullPathHash}")));

        sb.AppendLine("=== LIVE OBJECTS WITH A CONTROLLER NAMED *EVOLVE* ===");
        SafeEach(sb, () => UnityEngine.Object.FindObjectsOfType<Animator>(true)
            .Where(a => a != null && a.runtimeAnimatorController != null
                        && a.runtimeAnimatorController.name.IndexOf("Evolve", StringComparison.OrdinalIgnoreCase) >= 0)
            .Select(a => $"  {PathOf(a.gameObject)} active={a.gameObject.activeInHierarchy}"));

        sb.AppendLine("=== LIVE Animation COMPONENTS (legacy) ===");
        SafeEach(sb, () => UnityEngine.Object.FindObjectsOfType<Animation>(true)
            .Where(an => an != null && an.gameObject.scene.IsValid())
            .OrderBy(an => PathOf(an.gameObject))
            .Select(an => $"  {PathOf(an.gameObject)} active={an.gameObject.activeInHierarchy} " +
                          $"clip={(an.clip == null ? "<null>" : an.clip.name)} " +
                          $"playing={string.Join(",", an.Cast<AnimationState>().Where(s => s.enabled).Select(s => s.name))}"));

        sb.AppendLine();
    }

    /// <summary>tk2d libraries that carry the HUD frame animations, and the clips in them.</summary>
    private static void DumpClips(StringBuilder sb)
    {
        sb.AppendLine("=== tk2dSpriteAnimation LIBRARIES ===");
        SafeEach(sb, () => Resources.FindObjectsOfTypeAll<tk2dSpriteAnimation>()
            .Where(l => l != null)
            .OrderBy(l => l.name)
            .Select(l =>
            {
                var names = l.clips == null
                    ? Array.Empty<string>()
                    : l.clips.Where(c => c != null).Select(c => c.name).ToArray();
                var frame = names.Where(n => n.IndexOf("Frame", StringComparison.OrdinalIgnoreCase) >= 0).ToArray();
                return $"  lib '{l.name}' clips={names.Length} hudFrameClips=[{string.Join(" | ", frame)}]";
            })
            .Concat(new[]
            {
                "=== CLIPS IN *EVOLVE* LIBRARIES (all names) ===",
            })
            .Concat(Resources.FindObjectsOfTypeAll<tk2dSpriteAnimation>()
                .Where(l => l != null && l.name.IndexOf("Evolve", StringComparison.OrdinalIgnoreCase) >= 0)
                .SelectMany(l => (l.clips ?? Array.Empty<tk2dSpriteAnimationClip>())
                    .Where(c => c != null)
                    .Select(c => $"  [{l.name}] clip '{c.name}' frames={c.frames.Length} fps={c.fps} " +
                                 $"wrap={(c.wrapMode)} first={(c.frames.Length > 0 && c.frames[0].spriteCollection != null ? c.frames[0].spriteCollection.spriteCollectionName : "<null>")}"))));

        sb.AppendLine("=== LIVE tk2dSpriteAnimators ===");
        SafeEach(sb, () => UnityEngine.Object.FindObjectsOfType<tk2dSpriteAnimator>(true)
            .Where(a => a != null && a.gameObject.scene.IsValid())
            .OrderBy(a => PathOf(a.gameObject))
            .Select(a =>
            {
                var lib = a.Library;
                var names = lib == null || lib.clips == null
                    ? Array.Empty<string>()
                    : lib.clips.Where(c => c != null).Select(c => c.name).ToArray();
                return $"  {PathOf(a.gameObject)} active={a.gameObject.activeInHierarchy} " +
                       $"lib={(lib == null ? "<null>" : lib.name)} clips={names.Length} current={a.CurrentClip?.name}";
            }));

        sb.AppendLine("=== DISTINCT LIBRARIES ON LIVE tk2dSpriteAnimators ===");
        SafeEach(sb, () => UnityEngine.Object.FindObjectsOfType<tk2dSpriteAnimator>(true)
            .Where(a => a != null && a.Library != null)
            .Select(a => a.Library)
            .Distinct()
            .Select(lib => $"  '{lib.name}' clips=[{string.Join(" | ", (lib.clips ?? Array.Empty<tk2dSpriteAnimationClip>()).Where(c => c != null).Select(c => c.name))}]"));

        sb.AppendLine();
    }

    /// <summary>Animator controllers and the state names they hold.</summary>
    private static void DumpControllers(StringBuilder sb)
    {
        sb.AppendLine("=== ANIMATOR CONTROLLERS (loaded assets) ===");
        SafeEach(sb, () => Resources.FindObjectsOfTypeAll<RuntimeAnimatorController>()
            .Where(c => c != null)
            .OrderBy(c => c.name)
            .Select(c =>
            {
                var states = new List<string>();
                foreach (var clip in c.animationClips ?? Array.Empty<AnimationClip>())
                {
                    if (clip != null)
                    {
                        states.Add(clip.name);
                    }
                }

                return $"  ctrl '{c.name}' clips=[{string.Join(" | ", states)}]";
            }));

        sb.AppendLine();
    }

    /// <summary>The HUD hierarchy around the bind orb, so the frame objects can be named.</summary>
    private static void DumpHudObjects(StringBuilder sb)
    {
        sb.AppendLine("=== BindOrbHudFrame INSTANCES ===");
        SafeEach(sb, () => UnityEngine.Object.FindObjectsOfType<BindOrbHudFrame>(true)
            .Where(f => f != null)
            .Select(f =>
            {
                var animator = f.GetComponent<tk2dSpriteAnimator>();
                var proxy = f.GetComponent<SteelSoulAnimProxy>();
                return $"  {PathOf(f.gameObject)} scene={f.gameObject.scene.name} active={f.gameObject.activeInHierarchy} " +
                       $"animator={(animator == null ? "<null>" : animator.Library?.name ?? "<no lib>")} proxy={(proxy != null)} " +
                       $"children={f.transform.childCount}";
            }));

        sb.AppendLine("=== HUD CANVAS SUBTREE (depth 4, name-filtered) ===");
        SafeEach(sb, () =>
        {
            var canvas = GameObject.Find("HUD Canvas");
            if (canvas == null)
            {
                return new[] { "  <no object named 'HUD Canvas'>" };
            }

            var lines = new List<string>();
            Walk(canvas.transform, 0, 4, lines);
            return lines;
        });

        sb.AppendLine("=== SCENE ROOTS ===");
        SafeEach(sb, () =>
        {
            var names = new List<string>();
            var scene = UnityEngine.SceneManagement.SceneManager.GetActiveScene();
            foreach (var root in scene.GetRootGameObjects())
            {
                names.Add($"  {root.name} active={root.activeInHierarchy} children={root.transform.childCount}");
            }

            return names;
        });

        sb.AppendLine();
    }

    /// <summary>The full "Evolved" subtree with each renderer's sprite, plus that Animator's states.</summary>
    private static void DumpEvolvedTree(StringBuilder sb)
    {
        var root = Resources.FindObjectsOfTypeAll<GameObject>()
            .FirstOrDefault(g => g != null && g.name == "Evolved" && g.transform.parent != null
                                 && g.transform.parent.name == "Bind Orb");

        sb.AppendLine("=== EVOLVED SUBTREE (full depth) ===");
        if (root == null)
        {
            sb.AppendLine("  <no 'Evolved' object under 'Bind Orb'>");
        }
        else
        {
            var lines = new List<string>();
            DumpTree(root.transform, 0, lines);
            foreach (var line in lines)
            {
                sb.AppendLine(line);
            }
        }

        sb.AppendLine();
        sb.AppendLine("=== 'Evolved' ANIMATOR STATES ===");
        if (root == null)
        {
            sb.AppendLine("  <n/a>");
        }
        else
        {
            var animator = root.GetComponent<Animator>();
            if (animator == null)
            {
                sb.AppendLine("  <no Animator>");
            }
            else
            {
                sb.AppendLine($"  ctrl={(animator.runtimeAnimatorController == null ? "<null>" : animator.runtimeAnimatorController.name)} " +
                              $"layers={animator.layerCount} applyRootMotion={animator.applyRootMotion} " +
                              $"updateMode={animator.updateMode} culling={animator.cullingMode} " +
                              $"enabled={animator.enabled} goActive={animator.gameObject.activeSelf}");
                try
                {
                    var desc = animator.GetCurrentAnimatorStateInfo(0);
                    sb.AppendLine($"  state0 fullPathHash={desc.fullPathHash} len={desc.length:0.###} " +
                                  $"speed={desc.speed} loop={desc.loop} normalizedTime={desc.normalizedTime:0.###}");
                }
                catch (Exception e)
                {
                    sb.AppendLine($"  <state read error {e.GetType().Name}>");
                }
            }
        }

        sb.AppendLine();
    }

    /// <summary>Curve bindings of every "HUD Frame Evolve N" clip: which object/property it drives.</summary>
    private static void DumpEvolveClipBindings(StringBuilder sb)
    {
        sb.AppendLine("=== 'HUD Frame Evolve N' CURVE BINDINGS ===");
        SafeEach(sb, () =>
        {
            var lines = new List<string>();
            var clips = Resources.FindObjectsOfTypeAll<AnimationClip>()
                .Where(c => c != null && c.name.StartsWith("HUD Frame Evolve", StringComparison.Ordinal))
                .OrderBy(c => c.name.Length)
                .ThenBy(c => c.name)
                .ToArray();

            foreach (var clip in clips)
            {
                lines.Add($"-- clip '{clip.name}' len={clip.length:0.###}s");
                if (clip.events != null)
                {
                    foreach (var ev in clip.events)
                    {
                        lines.Add($"   event @{ev.time:0.###}s -> {ev.functionName}()");
                    }
                }
            }

            return lines;
        });

        sb.AppendLine();
    }

    /// <summary>Like <see cref="Walk"/> but keeps renderer details, which is what identifies each part.</summary>
    private static void DumpTree(Transform t, int depth, List<string> lines)
    {
        var sb = new StringBuilder();
        sb.Append(new string(' ', depth * 2)).Append(t.name);
        sb.Append(t.gameObject.activeSelf ? string.Empty : " [off]");
        sb.Append(" localPos=").Append(Vec(t.localPosition));
        sb.Append(" localScale=").Append(Vec(t.localScale));

        var sprite = t.GetComponent<SpriteRenderer>();
        if (sprite != null)
        {
            sb.Append(" sprite=").Append(sprite.sprite == null ? "<null>" : sprite.sprite.name);
            sb.Append(" color=").Append(sprite.color.ToString("F2"));
        }

        sb.Append(" {").Append(Components(t.gameObject)).Append('}');
        lines.Add(sb.ToString());

        for (var i = 0; i < t.childCount; i++)
        {
            DumpTree(t.GetChild(i), depth + 1, lines);
        }
    }

    private static string Vec(Vector3 v) => $"({v.x:0.###},{v.y:0.###},{v.z:0.###})";

    private static void Walk(Transform t, int depth, int maxDepth, List<string> lines)
    {
        if (depth > maxDepth)
        {
            return;
        }

        var evo = t.name.IndexOf("Evolve", StringComparison.OrdinalIgnoreCase) >= 0 ? " <<<EVOLVE" : string.Empty;
        lines.Add($"{new string(' ', depth * 2)}{t.name} {(t.gameObject.activeSelf ? "" : "[off]")} {{{Components(t.gameObject)}}}{evo}");
        for (var i = 0; i < t.childCount; i++)
        {
            Walk(t.GetChild(i), depth + 1, maxDepth, lines);
        }
    }

    private static string Components(GameObject go)
    {
        try
        {
            return string.Join(",", go.GetComponents<Component>()
                .Where(c => c != null)
                .Select(c => c.GetType().Name));
        }
        catch
        {
            return "<error>";
        }
    }

    /// <summary>
    /// The Evolve object the player actually sees. The HUD prefab is instantiated more than once and
    /// FindObjectsOfTypeAll also hands back the prefab asset itself, whose transform sits at the
    /// origin and whose parents are switched off. Cloning that copy puts the frame in the wrong
    /// place, so the live one is picked by looking at whether its parent chain is running.
    /// </summary>
    internal static GameObject? FindLiveEvolved()
    {
        var all = FindAllEvolved();
        return all.FirstOrDefault(g => g.transform.parent != null
                                       && g.transform.parent.gameObject.activeInHierarchy)
               ?? all.FirstOrDefault(g => g.scene.IsValid());
    }

    /// <summary>Every loaded "Evolved" object. There can be more than one: the HUD prefab is
    /// instantiated more than once and the copies report different active states, so picking the
    /// first one is how a clone ends up built from a dead copy.</summary>
    internal static List<GameObject> FindAllEvolved()
    {
        return Resources.FindObjectsOfTypeAll<GameObject>()
            .Where(g => g != null && g.name == "Evolved" && g.transform.parent != null
                        && g.transform.parent.name == "Bind Orb")
            .ToList();
    }

    /// <summary>Lists every Evolve object and its parent chain, to tell live copies from dead ones.</summary>
    internal static string DescribeAllEvolved()
    {
        var lines = new List<string>();
        var all = FindAllEvolved();
        lines.Add($"{all.Count} object(s) named 'Evolved' under a 'Bind Orb'");

        foreach (var go in all)
        {
            lines.Add($"  scene={(go.scene.IsValid() ? go.scene.name : "<asset>")} " +
                      $"instanceId={go.GetInstanceID()} activeSelf={go.activeSelf} " +
                      $"activeInHierarchy={go.activeInHierarchy} " +
                      $"local={Vec(go.transform.localPosition)} world={Vec(go.transform.position)}");
            lines.Add($"    chain {DescribeChain(go)}");
        }

        var orbs = Resources.FindObjectsOfTypeAll<GameObject>()
            .Where(g => g != null && g.name == "Bind Orb")
            .ToList();
        lines.Add($"{orbs.Count} object(s) named 'Bind Orb'");
        foreach (var orb in orbs)
        {
            lines.Add($"  scene={(orb.scene.IsValid() ? orb.scene.name : "<asset>")} " +
                      $"instanceId={orb.GetInstanceID()} activeSelf={orb.activeSelf} " +
                      $"activeInHierarchy={orb.activeInHierarchy} " +
                      $"local={Vec(orb.transform.localPosition)} world={Vec(orb.transform.position)} " +
                      $"children={orb.transform.childCount}");
        }

        var spools = Resources.FindObjectsOfTypeAll<GameObject>()
            .Where(g => g != null && g.name == "Spool")
            .ToList();
        lines.Add($"{spools.Count} object(s) named 'Spool'");
        foreach (var spool in spools)
        {
            lines.Add($"  scene={(spool.scene.IsValid() ? spool.scene.name : "<asset>")} " +
                      $"instanceId={spool.GetInstanceID()} activeSelf={spool.activeSelf} " +
                      $"activeInHierarchy={spool.activeInHierarchy} " +
                      $"local={Vec(spool.transform.localPosition)} world={Vec(spool.transform.position)} " +
                      $"children={spool.transform.childCount}");
        }

        return string.Join("\n", lines);
    }

    /// <summary>
    /// Builds a clone of the Evolve frame. It is parented to the same parent the game uses and
    /// keeps the original's local transform, so the artwork lands exactly where the game puts it.
    /// </summary>
    /// <param name="includeFakeHealth">
    /// Keep the object's own "Fake Health" counter. The Silk Mother sequence uses it to stand in for
    /// the health row while the real HUD is hidden; drawn over a live HUD it just adds a second,
    /// differently patterned mask on top of the player's own, so it is dropped by default.
    /// </param>
    internal static GameObject? MakeClone(out string note, bool includeFakeHealth = false)
    {
        note = string.Empty;

        var all = FindAllEvolved();
        if (all.Count == 0)
        {
            note = "no 'Evolved' object found";
            return null;
        }

        var source = FindLiveEvolved() ?? all[0];
        note = $"source instanceId={source.GetInstanceID()} scene={(source.scene.IsValid() ? source.scene.name : "<asset>")} " +
               $"({all.Count} candidate(s))";

        var parent = source.transform.parent;
        var clone = UnityEngine.Object.Instantiate(source, parent);
        clone.name = "HornetCrestEvolveFrame";
        clone.transform.localPosition = source.transform.localPosition;
        clone.transform.localRotation = source.transform.localRotation;
        clone.transform.localScale = source.transform.localScale;

        foreach (var events in clone.GetComponentsInChildren<CameraControlAnimationEvents>(true))
        {
            UnityEngine.Object.Destroy(events);
        }

        SilenceAudio(clone);

        var dropped = new List<string>();
        var fakeHealth = clone.transform.Find("Fake Health");
        if (!includeFakeHealth && fakeHealth != null)
        {
            UnityEngine.Object.Destroy(fakeHealth.gameObject);
            dropped.Add("Fake Health");
        }

        clone.SetActive(true);

        note += $" | parented to '{PathOf(parent.gameObject)}' local={Vec(clone.transform.localPosition)} " +
                $"world={Vec(clone.transform.position)} activeInHierarchy={clone.activeInHierarchy}";
        if (dropped.Count > 0)
        {
            note += $" | dropped [{string.Join(", ", dropped)}]";
        }

        return clone;
    }

    /// <summary>
    /// Makes a clone silent. An AudioSource cannot be destroyed while AudioSourceGamePause still
    /// requires it, so the dependent component goes first and survivors are muted.
    /// </summary>
    private static void SilenceAudio(GameObject clone)
    {
        foreach (var pause in clone.GetComponentsInChildren<AudioSourceGamePause>(true))
        {
            UnityEngine.Object.Destroy(pause);
        }

        foreach (var source in clone.GetComponentsInChildren<AudioSource>(true))
        {
            source.playOnAwake = false;
            source.Stop();
            source.volume = 0f;
            source.mute = true;
        }
    }

    /// <summary>
    /// Compares where the game's own Evolve object sits against where a clone lands. Cloning to the
    /// wrong parent shifts the whole frame, so this prints the local transforms of every link in
    /// the chain plus the world position of each renderer.
    /// </summary>
    internal static string DescribeGeometry(GameObject? evolved, GameObject? clone)
    {
        var lines = new List<string>();

        if (evolved != null)
        {
            lines.Add($"original '{PathOf(evolved)}' activeInHierarchy={evolved.activeInHierarchy}");
            for (var t = evolved.transform; t != null; t = t.parent)
            {
                lines.Add($"  {t.name}: local={Vec(t.localPosition)} world={Vec(t.position)} " +
                          $"scale={Vec(t.localScale)} activeSelf={t.gameObject.activeSelf} " +
                          $"activeInHierarchy={t.gameObject.activeInHierarchy}");
            }

            lines.Add("  original renderers (world position, sprite):");
            foreach (var renderer in evolved.GetComponentsInChildren<SpriteRenderer>(true))
            {
                lines.Add($"    {renderer.name}: world={Vec(renderer.transform.position)} " +
                          $"sprite={(renderer.sprite == null ? "<null>" : renderer.sprite.name)} " +
                          $"boundsCenter={Vec(renderer.bounds.center)} size={Vec(renderer.bounds.size)}");
            }
        }
        else
        {
            lines.Add("original: <not found>");
        }

        if (clone != null)
        {
            lines.Add($"clone '{PathOf(clone)}' activeInHierarchy={clone.activeInHierarchy}");
            lines.Add($"  local={Vec(clone.transform.localPosition)} world={Vec(clone.transform.position)}");
            lines.Add("  clone renderers (world position, sprite):");
            foreach (var renderer in clone.GetComponentsInChildren<SpriteRenderer>(true))
            {
                lines.Add($"    {renderer.name}: world={Vec(renderer.transform.position)} " +
                          $"sprite={(renderer.sprite == null ? "<null>" : renderer.sprite.name)} " +
                          $"boundsCenter={Vec(renderer.bounds.center)} size={Vec(renderer.bounds.size)}");
            }
        }

        return string.Join("\n", lines);
    }

    /// <summary>The game's own Evolve frame object that sits under the bind orb.</summary>
    internal static GameObject? FindEvolved()
    {
        return FindLiveEvolved() ?? FindAllEvolved().FirstOrDefault();
    }

    /// <summary>
    /// Forces the Evolve Animator to come alive before playing. The object sits under a HudCamera
    /// chain that the game keeps closed outside its cutscene, so its controller was never
    /// instantiated and reports zero layers until it is switched on and ticked once.
    /// </summary>
    internal static string ForceActivateAndPlay(GameObject obj, string state, float speed)
    {
        var animator = obj.GetComponent<Animator>();
        if (animator == null)
        {
            return "<no Animator>";
        }

        var report = new StringBuilder();
        report.Append("before: ").AppendLine(DescribeAnimator(obj));

        var wasActive = obj.activeSelf;
        obj.SetActive(true);
        report.Append($"setActive(true): activeInHierarchy={obj.activeInHierarchy} ").AppendLine(DescribeAnimator(obj));
        if (!obj.activeInHierarchy)
        {
            report.AppendLine("  (parent chain still closed - controller cannot instantiate)");
        }

        animator.Update(0f);
        report.Append("after tick: ").AppendLine(DescribeAnimator(obj));

        animator.speed = speed;
        animator.Play(state, 0, 0f);
        animator.Update(0f);
        report.Append($"Play('{state}', speed={speed:0.##}): ").AppendLine(DescribeAnimator(obj));
        report.AppendLine(DescribeSprites(obj, "sprites"));

        if (!wasActive && speed <= 0f)
        {
            obj.SetActive(false);
            report.AppendLine("(object switched back off; it was off before)");
        }

        return report.ToString();
    }

    /// <summary>
    /// Clones the Evolve object onto a node the game keeps active and runs one state there. The
    /// original sits under a HudCamera chain that the game's own HUDCamera component force-closes
    /// every frame, so switching that chain on by hand does nothing - a clone with the same child
    /// names is what actually renders. Usage: evopreview &lt;1..12&gt; [shot-prefix] [seconds]
    /// </summary>
    internal static IEnumerator PreviewState(GameObject evolved, string state, string shotPrefix, float seconds)
    {
        var clone = MakeClone(out var note);
        if (clone == null)
        {
            Plugin.Log($"evopreview: {note}");
            yield break;
        }

        Plugin.Log($"evopreview: {note}");

        var animator = clone.GetComponent<Animator>();

        try
        {
            yield return null;
            yield return new WaitForEndOfFrame();
            Plugin.Log($"evopreview: after a frame -> {(animator == null ? "<no Animator>" : DescribeAnimator(clone))}");

            var particleCount = clone.GetComponentsInChildren<ParticleSystem>(true).Length;
            Plugin.Log($"evopreview: clone has {clone.transform.childCount} children, {particleCount} particle systems");

            if (animator != null)
            {
                animator.speed = 1f;
                animator.Play(state, 0, 0f);
                animator.Update(0f);
                Plugin.Log($"evopreview: Play('{state}') -> {DescribeAnimator(clone)}");
                Plugin.Log($"   {DescribeSprites(clone, "sprites@0")}");
            }

            Directory.CreateDirectory(Plugin.ShotDir);
            var written = 0;
            for (var elapsed = 0f; elapsed < seconds; elapsed += 0.1f)
            {
                yield return new WaitForEndOfFrame();
                if (written % 2 == 0)
                {
                    Plugin.Log($"evopreview t={elapsed:0.0}s {DescribeAnimator(clone)}");
                    Plugin.Log($"   {DescribeSprites(clone, "sprites")}");
                }

                written++;
                ScreenCapture.CaptureScreenshot(Path.Combine(Plugin.ShotDir, $"{shotPrefix}-{written:00}.png"));
            }

            Plugin.Log($"evopreview: {written} screenshots written");
        }
        finally
        {
            UnityEngine.Object.Destroy(clone);
            Plugin.Log("evopreview: clone destroyed");
        }
    }

    /// <summary>
    /// Walks every "Evolve N" state in one pass on a single clone and reports which renderers each
    /// stage actually lights up, with one screenshot each. That is what tells the stages apart,
    /// because stage one only drives Main/Core and the later ones bring in the spikes and fins.
    /// Usage: evoscan [shot-prefix]
    /// </summary>
    internal static IEnumerator ScanStates(GameObject evolved, string shotPrefix)
    {
        var clone = MakeClone(out var note);
        if (clone == null)
        {
            Plugin.Log($"evoscan: {note}");
            yield break;
        }

        Plugin.Log($"evoscan: {note}");
        yield return null;
        yield return new WaitForEndOfFrame();

        var animator = clone.GetComponent<Animator>();
        Plugin.Log($"evoscan: clone ready activeInHierarchy={clone.activeInHierarchy} " +
                   $"{(animator == null ? "<no Animator>" : DescribeAnimator(clone))}");

        Directory.CreateDirectory(Plugin.ShotDir);

        try
        {
            for (var i = 1; i <= 12 && animator != null; i++)
            {
                var state = $"Evolve {i}";
                var report = SampleOneState(animator, clone, state);
                yield return new WaitForEndOfFrame();
                Plugin.Log($"evoscan [{i}] {report}");
                ScreenCapture.CaptureScreenshot(Path.Combine(Plugin.ShotDir, $"{shotPrefix}-{i:00}.png"));
            }
        }
        finally
        {
            UnityEngine.Object.Destroy(clone);
            Plugin.Log("evoscan: clone destroyed");
        }
    }

    /// <summary>Pins one state at half time and reports which renderers it lights up.</summary>
    private static string SampleOneState(Animator animator, GameObject clone, string state)
    {
        var visible = new List<string>();
        string header;
        try
        {
            animator.speed = 0f;
            animator.Play(state, 0, 0.5f);
            animator.Update(0f);
            var info = animator.GetCurrentAnimatorStateInfo(0);
            foreach (var part in SpritePairs(clone))
            {
                if (part.Value != null)
                {
                    visible.Add($"{part.Key}={part.Value}");
                }
            }

            header = $"'{state}' len={info.length:0.###}s visible({visible.Count})";
        }
        catch (Exception e)
        {
            return $"'{state}' threw {e.GetType().Name}: {e.Message}";
        }

        return $"{header}={(visible.Count == 0 ? "<none>" : string.Join(" ", visible))}";
    }

    /// <summary>Name to sprite-name pairs for every renderer under the object.</summary>
    private static List<KeyValuePair<string, string?>> SpritePairs(GameObject obj)
    {
        var pairs = new List<KeyValuePair<string, string?>>();
        CollectPairs(obj.transform, pairs);
        return pairs;
    }

    private static void CollectPairs(Transform t, List<KeyValuePair<string, string?>> pairs)
    {
        var renderer = t.GetComponent<SpriteRenderer>();
        if (renderer != null)
        {
            pairs.Add(new KeyValuePair<string, string?>(
                t.name,
                renderer.sprite == null ? null : renderer.sprite.name));
        }

        for (var i = 0; i < t.childCount; i++)
        {
            CollectPairs(t.GetChild(i), pairs);
        }
    }

    /// <summary>
    /// Drives the game's own silk death HUD. Its PlayMaker FSM registers "SILK DEATH HUD ADVANCE"
    /// and "SILK DEATH HUD FINAL" as event registers, and each advance both switches the Evolved
    /// object on and steps it to the next "Evolve N" state - the same path the Silk Mother
    /// sequence takes. This sends exactly those events, so nothing here is a reimplementation.
    /// </summary>
    /// <summary>
    /// Finds the PlayMaker FSM that owns the silk death HUD (the one whose states appear in the
    /// camel-case string table alongside "SILK DEATH HUD ADVANCE"), and reports where it lives.
    /// </summary>
    internal static IEnumerator DriveHud(GameObject evolved, string mode, string? shotPrefix)
    {
        var fsm = FindSilkDeathFsm(out var fsmPath);
        Plugin.Log($"evohud: silk death FSM = {(fsm == null ? "<not found>" : fsm.name)} at '{fsmPath}' " +
                   $"activeSelf={(fsm == null ? false : fsm.gameObject.activeSelf)} " +
                   $"activeInHierarchy={(fsm == null ? false : fsm.gameObject.activeInHierarchy)}");

        if (fsm == null)
        {
            yield break;
        }

        var host = fsm.gameObject;
        var chainWasActive = host.activeInHierarchy;
        var step = 0;
        var shots = 0;
        var rounds = mode == "final" ? 1 : 12;
        var eventName = mode == "final" ? "SILK DEATH HUD FINAL" : "SILK DEATH HUD ADVANCE";
        var restoreList = Ancestors(host)
            .Select(t => (T: t, Active: t.gameObject.activeSelf))
            .ToList();

        Plugin.Log($"evohud: chain {DescribeChain(host)}");

        for (var i = 0; i < rounds; i++)
        {
            // The FSM only receives events while its GameObject is active, and the whole HUD camera
            // branch is closed outside the cutscene, so it is switched on around each send.
            foreach (var t in Ancestors(host))
            {
                t.gameObject.SetActive(true);
            }

            yield return null;
            yield return new WaitForEndOfFrame();

            EventRegister.SendEvent(eventName);
            yield return null;
            yield return new WaitForEndOfFrame();
            yield return null;

            step++;
            Plugin.Log($"evohud [{step}] '{eventName}' hostActive={host.activeInHierarchy} state='{fsm.ActiveStateName}' " +
                       $"evolvedActive={evolved.activeInHierarchy} {DescribeAnimator(evolved)}");
            Plugin.Log($"   {DescribeSprites(evolved, "sprites")}");

            if (!string.IsNullOrEmpty(shotPrefix))
            {
                Directory.CreateDirectory(Plugin.ShotDir);
                shots++;
                ScreenCapture.CaptureScreenshot(Path.Combine(Plugin.ShotDir, $"{shotPrefix}-{shots:00}.png"));
            }
        }

        for (var i = restoreList.Count - 1; i >= 0; i--)
        {
            restoreList[i].T.gameObject.SetActive(restoreList[i].Active);
        }

        Plugin.Log($"evohud: done after {step} event(s), chain was active={chainWasActive}, restored");
    }

    /// <summary>Parent chain from the root down to (but excluding) the object itself.</summary>
    private static List<Transform> Ancestors(GameObject go)
    {
        var list = new List<Transform>();
        for (var t = go.transform.parent; t != null; t = t.parent)
        {
            list.Add(t);
        }

        list.Reverse();
        return list;
    }

    /// <summary>
    /// The silk death HUD FSM. It lives on "Bind Orb" itself and is the one whose state list holds
    /// "Evolve" / "Begin Evolve" / "Start Auto" together with the SILK DEATH HUD ADVANCE event.
    /// </summary>
    private static PlayMakerFSM? FindSilkDeathFsm(out string path)
    {
        path = "<none>";
        foreach (var fsm in Resources.FindObjectsOfTypeAll<PlayMakerFSM>())
        {
            if (fsm == null)
            {
                continue;
            }

            try
            {
                var events = fsm.FsmEvents;
                if (events == null ||
                    !events.Any(ev => ev != null && ev.Name == "SILK DEATH HUD ADVANCE"))
                {
                    continue;
                }

                var states = fsm.FsmStates;
                if (states == null || !states.Any(st => st != null && st.Name == "Begin Evolve"))
                {
                    continue;
                }

                path = PathOf(fsm.gameObject);
                return fsm;
            }
            catch
            {
                // An FSM that has not started can refuse to hand over its states; skip it.
            }
        }

        return null;
    }

    /// <summary>Every FSM that mentions silk death, for when the primary lookup misses.</summary>
    internal static string DescribeSilkDeathFsms()
    {
        var all = Resources.FindObjectsOfTypeAll<PlayMakerFSM>().Where(f => f != null).ToArray();
        var lines = new List<string> { $"  total PlayMakerFSM loaded: {all.Length}" };

        foreach (var fsm in all)
        {
            string states;
            string events;
            try
            {
                var list = fsm.FsmStates;
                states = list == null
                    ? "<null>"
                    : string.Join(", ", list.Where(s => s != null).Select(s => s.Name));
            }
            catch (Exception e)
            {
                states = $"<states threw {e.GetType().Name}>";
            }

            try
            {
                var list = fsm.FsmEvents;
                events = list == null
                    ? "<null>"
                    : string.Join(", ", list.Where(ev => ev != null).Select(ev => ev.Name));
            }
            catch (Exception e)
            {
                events = $"<events threw {e.GetType().Name}>";
            }

            var interesting = states.IndexOf("Silk Death", StringComparison.OrdinalIgnoreCase) >= 0
                              || events.IndexOf("SILK DEATH", StringComparison.OrdinalIgnoreCase) >= 0
                              || states.IndexOf("Evolve", StringComparison.OrdinalIgnoreCase) >= 0;
            if (!interesting)
            {
                continue;
            }

            lines.Add($"  '{fsm.name}' on {PathOf(fsm.gameObject)} activeSelf={fsm.gameObject.activeSelf} " +
                      $"activeInHierarchy={fsm.gameObject.activeInHierarchy} enabled={fsm.enabled}");
            lines.Add($"      states=[{states}]");
            lines.Add($"      events=[{events}]");
        }

        return string.Join("\n", lines);
    }

    /// <summary>Samples a fixed animation state at several points without letting it advance.</summary>
    internal static IEnumerator SampleState(GameObject obj, string state, string? shotPrefix)
    {
        var animator = obj.GetComponent<Animator>();
        if (animator == null)
        {
            yield break;
        }

        var offsets = new[] { 0f, 0.1f, 0.3f, 0.6f, 0.9f };
        var shot = 0;
        foreach (var offset in offsets)
        {
            animator.Play(state, 0, offset);
            animator.Update(0f);
            yield return new WaitForEndOfFrame();
            Plugin.Log($"sample '{state}' norm={offset:0.00} {DescribeAnimator(obj)}");
            Plugin.Log($"   {DescribeSprites(obj, "sprites")}");

            if (!string.IsNullOrEmpty(shotPrefix))
            {
                Directory.CreateDirectory(Plugin.ShotDir);
                shot++;
                ScreenCapture.CaptureScreenshot(Path.Combine(Plugin.ShotDir, $"{shotPrefix}-{shot:00}.png"));
            }
        }

        Plugin.Log($"sample '{state}' done");
    }

    /// <summary>
    /// The camera branch that holds the Evolve object, walked to depth 3. It is closed outside the
    /// cutscene, and an Animator under a closed chain never instantiates its controller.
    /// </summary>
    internal static string DescribeCameraSubtree()
    {
        var cam = GameObject.Find("_GameCameras");
        if (cam == null)
        {
            return "<no _GameCameras>";
        }

        var lines = new List<string>();
        Walk(cam.transform, 0, 3, lines);
        return string.Join("\n", lines);
    }

    /// <summary>Siblings of the Evolve object, so the normal frame can be told apart from it.</summary>
    internal static string DescribeSiblings()
    {
        var evolved = FindEvolved();
        if (evolved == null)
        {
            return "<no Evolved>";
        }

        var parent = evolved.transform.parent;
        var parts = new List<string>();
        for (var i = 0; i < parent.childCount; i++)
        {
            var child = parent.GetChild(i);
            var sprite = child.GetComponent<SpriteRenderer>();
            parts.Add($"[{i}] {child.name}{(child.gameObject.activeSelf ? string.Empty : "(off)")}" +
                      $"{{{(sprite == null || sprite.sprite == null ? "-" : sprite.sprite.name)}}}");
        }

        return $"{PathOf(parent.gameObject)} ({parent.childCount}) -> {string.Join(" ", parts)}";
    }

    /// <summary>Active state of every ancestor, which explains why an object will not come on.</summary>
    internal static string DescribeChain(GameObject? obj)
    {
        if (obj == null)
        {
            return "<null>";
        }

        var parts = new List<string>();
        var t = obj.transform;
        while (t != null)
        {
            parts.Add($"{t.name}={t.gameObject.activeSelf}");
            t = t.parent;
        }

        parts.Reverse();
        return string.Join(" > ", parts);
    }

    internal static string DescribeAnimator(GameObject obj)
    {
        try
        {
            var animator = obj.GetComponent<Animator>();
            if (animator == null)
            {
                return "<no Animator>";
            }

            var ctrl = animator.runtimeAnimatorController;
            var info = animator.GetCurrentAnimatorStateInfo(0);
            return $"ctrl={(ctrl == null ? "<null>" : ctrl.name)} layers={animator.layerCount} " +
                   $"updateMode={animator.updateMode} culling={animator.cullingMode} enabled={animator.enabled} " +
                   $"stateLen={info.length:0.###} norm={info.normalizedTime:0.###} speed={info.speed:0.##} " +
                   $"hash={info.fullPathHash}";
        }
        catch (Exception e)
        {
            return $"<animator read error {e.GetType().Name}: {e.Message}>";
        }
    }

    /// <summary>Sprite name per part, which is what actually shows whether a clip is driving them.</summary>
    internal static string DescribeSprites(GameObject obj, string label)
    {
        var parts = new List<string>();
        CollectSprites(obj.transform, parts);
        return $"{label}: {string.Join(" | ", parts)}";
    }

    private static void CollectSprites(Transform t, List<string> parts)
    {
        var renderer = t.GetComponent<SpriteRenderer>();
        if (renderer != null)
        {
            parts.Add($"{t.name}={(renderer.sprite == null ? "<null>" : renderer.sprite.name)}");
        }

        for (var i = 0; i < t.childCount; i++)
        {
            CollectSprites(t.GetChild(i), parts);
        }
    }

    /// <summary>
    /// Samples the evolver over a couple of seconds so the frames it walks through are visible in
    /// the log, and captures screenshots when an output prefix is given.
    /// </summary>
    internal static IEnumerator TraceEvolved(GameObject obj, string? shotPrefix)
    {
        var sampleInterval = 0.1f;
        var took = 0;
        for (var elapsed = 0f; elapsed <= 2.05f; elapsed += sampleInterval)
        {
            yield return new WaitForSecondsRealtime(sampleInterval);
            took++;
            Plugin.Log($"evofx t={elapsed + sampleInterval:0.0}s {DescribeAnimator(obj)}");
            Plugin.Log($"   {DescribeSprites(obj, "sprites")}");

            if (!string.IsNullOrEmpty(shotPrefix))
            {
                Directory.CreateDirectory(Plugin.ShotDir);
                ScreenCapture.CaptureScreenshot(
                    Path.Combine(Plugin.ShotDir, $"{shotPrefix}-{took:00}.png"));
            }
        }

        Plugin.Log("evofx trace done");
    }

    internal static string PathOf(GameObject? go)    {
        if (go == null)
        {
            return "<null>";
        }

        try
        {
            var parts = new List<string>();
            var t = go.transform;
            while (t != null)
            {
                parts.Add(t.name);
                t = t.parent;
            }

            parts.Reverse();
            return string.Join("/", parts);
        }
        catch
        {
            return go.name;
        }
    }

    private static void SafeEach(StringBuilder sb, Func<IEnumerable<string>> items)
    {
        try
        {
            foreach (var line in items())
            {
                sb.AppendLine(line);
            }
        }
        catch (Exception e)
        {
            sb.AppendLine($"  <error {e.GetType().Name}: {e.Message}>");
        }

        sb.AppendLine();
    }
}
