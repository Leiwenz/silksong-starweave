using System;
using System.Collections.Generic;
using System.Linq;
using System.Reflection;
using GlobalSettings;
using TeamCherry.Localization;
using UnityEngine;

namespace HornetCrest;

/// <summary>Where the crest's artwork comes from.</summary>
internal enum CrestIconSource
{
    /// <summary>Borrow the Hunter's final tier (猎手最终版, Hunter_v3).</summary>
    HunterFinal,

    /// <summary>Use the drawing shipped inside this assembly.</summary>
    Custom,
}

/// <summary>
/// Builds and registers the custom "大黄蜂" crest.
///
/// Design: the crest reuses the Wanderer crest asset as its template, which is what gives it
/// Wanderer's moveset and attack speed (heroConfig -> HeroControllerConfig -> animation override
/// lib + attack durations). Attack range is transferred separately by <see cref="AttackRangeTransfer"/>,
/// and the bind / combo passives are supplied by <see cref="CrestGatePatches"/>.
/// </summary>
internal static class CrestFactory
{
    public const string Id = "HornetCrest";

    private const string Sheet = "Tools";
    private const string NameKey = "CREST_BUMBLEBEE_NAME";
    private const string DescKey = "CREST_BUMBLEBEE_DESC";

    private const string NameText = "大黄蜂";
    private const string DescText = "漫游者的招式与攻速，收割者的攻击距离，萨满的飞行剑气。缚丝后陷入狂暴并收割灵丝，连续命中提升伤害。";

    public static ToolCrest? Crest { get; private set; }

    /// <summary>The save the crest has already been granted in; see EnsureGranted.</summary>
    private static PlayerData? _grantedFor;

    /// <summary>True while our crest is the equipped crest.</summary>
    public static bool IsEquipped
    {
        get
        {
            try
            {
                return PlayerData.instance != null && PlayerData.instance.CurrentCrestID == Id;
            }
            catch
            {
                return false;
            }
        }
    }

    /// <summary>Which artwork the crest wears; see <see cref="CrestIconSource"/>.</summary>
    internal static CrestIconSource IconSource = CrestIconSource.HunterFinal;

    /// <summary>
    /// Set when the player starts a brand new game. The crest is then put on as soon as the game
    /// has built it, and re-asserted until the hero is really in a gameplay scene, because the
    /// opening sequence equips its own default crest partway through.
    /// </summary>
    private static bool _startingCrestPending;

    /// <summary>Called when a new game begins; see <see cref="_startingCrestPending"/>.</summary>
    public static void NoteNewGame()
    {
        _startingCrestPending = true;
        Plugin.Log("new game started; the crest will be equipped once the game is ready");
    }

    /// <summary>Puts the crest on at the start of a new game. Safe to call every frame.</summary>
    public static void MaintainStartingCrest(HeroController? hc)
    {
        if (!_startingCrestPending || Crest == null || PlayerData.instance == null)
        {
            return;
        }

        if (!IsEquipped)
        {
            var previous = PlayerData.instance.CurrentCrestID;
            ToolItemManager.SetEquippedCrest(Id);
            Plugin.Log($"new game: equipped '{Id}' (was '{previous}')");
            return;
        }

        // Only stop re-asserting once the hero is past the opening and into a real scene.
        if (hc != null && hc.isGameplayScene)
        {
            _startingCrestPending = false;
            Plugin.Log("new game: crest equipped and the game has settled");
        }
    }

    /// <summary>Forces the pending state on, so the new-game path can be exercised without a new save.</summary>
    public static void SimulateNewGame() => NoteNewGame();

    /// <summary>
    /// Drops our crest out of the live crest list, which is what a new game's asset reload does.
    /// Used to check that EnsureRegistered notices and puts it back, without having to start a new
    /// save. Returns a description of what happened.
    /// </summary>
    public static string DropFromListForTest()
    {
        var manager = ManagerSingleton<ToolItemManager>.Instance;
        if (manager?.crestList == null)
        {
            return "no crest list";
        }

        var removed = Crest != null && manager.crestList.Remove(Crest);
        return $"removed={removed} listNow=[{string.Join(",", manager.crestList.Where(c => c != null).Select(c => c.name))}] " +
               $"byName={(manager.crestList.GetByName(Id) == null ? "<null>" : Id)}";
    }

    /// <summary>Whether a new game is still waiting for the crest to be put on.</summary>
    public static bool StartingCrestPending => _startingCrestPending;

    /// <summary>Creates and registers the crest if the game is far enough along to accept it.</summary>
    public static bool EnsureRegistered()
    {
        var manager = ManagerSingleton<ToolItemManager>.Instance;
        if (manager?.crestList == null)
        {
            return false;
        }

        // Starting a new game throws the old ToolItemManager away and builds a fresh crest list from
        // the prefab, which does not contain our runtime-made crest. The cache from the previous
        // save would otherwise make this method return early forever, leaving the game unable to
        // resolve the equipped crest id: GetCrestByName returns null, the hero's crestConfig stays
        // null, and the game loops trying to fix it. So the cache is only trusted while the live
        // list still holds that exact object.
        if (Crest != null && !manager.crestList.Any(c => ReferenceEquals(c, Crest)))
        {
            Plugin.Log("crest list no longer holds our crest (new game or rebuilt list); re-registering");
            Crest = null;
            _grantedFor = null;
        }

        if (Crest != null)
        {
            InjectText();
            return true;
        }

        var template = Gameplay.WandererCrest;
        if (template == null)
        {
            return false;
        }

        // A crest with our id is already in the list: adopt it rather than adding a second copy.
        if (manager.crestList.Any(c => c != null && c.name == Id))
        {
            Crest = manager.crestList.First(c => c != null && c.name == Id);
            InjectText();
            return true;
        }

        var crest = UnityEngine.Object.Instantiate(template);
        crest.name = Id;
        crest.displayName = new LocalisedString(Sheet, NameKey);
        crest.description = new LocalisedString(Sheet, DescKey);
        crest.isHidden = false;
        crest.hasCustomAction = false;
        crest.slots = BuildSlots();

        // heroConfig deliberately stays Wanderer's: that single reference is what makes the game
        // pick the Wanderer attack group, its slash objects, its body animations and its timings.
        ApplyOwnArtwork(crest, template);

        manager.crestList.Add(crest);
        Crest = crest;

        InjectText();

        Plugin.Log($"registered crest '{Id}' (heroConfig={crest.HeroConfig?.name}, slots={crest.slots.Length})");
        return true;
    }

    /// <summary>
    /// Marks the crest owned in the save file without touching achievement progress.
    /// Kept separate from registration because PlayerData may not exist yet when the crest list is
    /// first built; safe to call every frame.
    /// </summary>
    public static void EnsureGranted()
    {
        var crest = Crest;
        if (crest == null)
        {
            return;
        }

        try
        {
            var player = PlayerData.instance;
            var save = player?.ToolEquips;
            if (save == null)
            {
                return;
            }

            // Keyed on the save, not on a one-shot latch: a new game brings a fresh PlayerData in
            // which the crest is not owned yet, and a latch left over from the previous save would
            // silently skip granting it there.
            if (ReferenceEquals(player, _grantedFor))
            {
                return;
            }

            if (!save.GetData(Id).IsUnlocked)
            {
                save.SetData(Id, new ToolCrestsData.Data
                {
                    IsUnlocked = true,
                    Slots = crest.slots
                        .Select(_ => new ToolCrestsData.SlotData { EquippedTool = null, IsUnlocked = true })
                        .ToList(),
                    DisplayNewIndicator = true,
                });
                Plugin.Log("granted crest in save data");
            }

            _grantedFor = player;
        }
        catch (Exception e)
        {
            Plugin.Log($"EnsureGranted failed: {e}");
        }
    }

    /// <summary>Adds the crest's name/description to the live localisation sheet.</summary>
    /// <summary>
    /// Gives the cloned crest its artwork. By default it borrows the Hunter's final tier, which is
    /// what the crest is meant to look like; the hand-drawn alternative stays available behind
    /// <see cref="IconSource"/>. The sprite fields are private serialised members, so they are
    /// written by reflection; the instance was created by this mod a few lines earlier and is not
    /// shared, so nothing else is affected.
    /// </summary>
    private static void ApplyOwnArtwork(ToolCrest crest, ToolCrest template)
    {
        if (IconSource == CrestIconSource.Custom)
        {
            if (!CrestArt.EnsureBuilt(template.CrestSprite))
            {
                Plugin.Log("crest art: keeping the cloned crest's original artwork");
                return;
            }

            TrySetSprite(crest, "crestSprite", CrestArt.Sprite);
            TrySetSprite(crest, "crestSilhouette", CrestArt.Silhouette);
            TrySetSprite(crest, "crestGlow", CrestArt.Glow);
            return;
        }

        // 猎手最终版 is Hunter_v3, which is the tier wearing the lvl4 artwork.
        var source = Gameplay.HunterCrest3;
        if (source == null)
        {
            Plugin.Log("crest art: HunterCrest3 is not available; keeping the cloned artwork");
            return;
        }

        TrySetSprite(crest, "crestSprite", source.CrestSprite);
        TrySetSprite(crest, "crestSilhouette", source.CrestSilhouette);
        TrySetSprite(crest, "crestGlow", source.CrestGlow);
    }

    private static void TrySetSprite(ToolCrest crest, string fieldName, Sprite? value)
    {
        if (value == null)
        {
            return;
        }

        try
        {
            var field = typeof(ToolCrest).GetField(fieldName,
                BindingFlags.Instance | BindingFlags.NonPublic);
            if (field == null)
            {
                Plugin.Log($"crest art: no field '{fieldName}' on ToolCrest");
                return;
            }

            field.SetValue(crest, value);
            Plugin.Log($"crest art: {fieldName} <- {value.name} ({value.rect.width:0}x{value.rect.height:0})");
        }
        catch (Exception e)
        {
            Plugin.Log($"crest art: setting {fieldName} failed: {e.GetType().Name} {e.Message}");
        }
    }

    /// <summary>Reports what artwork the crest currently carries, for verification.</summary>
    public static string DescribeArtwork()
    {
        var crest = Crest;
        if (crest == null)
        {
            return "crest art: <crest not registered>";
        }

        var hunter = Gameplay.HunterCrest3;
        var sprite = crest.CrestSprite;
        var silhouette = crest.CrestSilhouette;
        var glow = crest.CrestGlow;
        return $"crest art: source={IconSource} " +
               $"crest={(sprite == null ? "<null>" : $"{sprite.name} {sprite.rect.width:0}x{sprite.rect.height:0} @{sprite.pixelsPerUnit:0.##}ppu")} " +
               $"silhouette={(silhouette == null ? "<null>" : silhouette.name)} " +
               $"glow={(glow == null ? "<null>" : glow.name)} | " +
               $"hunter_final={(hunter == null ? "<null>" : hunter.CrestSprite?.name ?? "<null>")}";
    }

    public static void InjectText()
    {
        try
        {
            var sheets = Language._currentEntrySheets;
            if (sheets == null || !sheets.TryGetValue(Sheet, out var tools) || tools == null)
            {
                return;
            }

            tools[NameKey] = NameText;
            tools[DescKey] = DescText;
        }
        catch (Exception e)
        {
            Plugin.Log($"InjectText failed: {e.Message}");
        }
    }

    /// <summary>
    /// Three red slots and three silk skill slots. The blue and yellow slots are gone: this crest
    /// carries every blue and yellow tool's effect innately instead (see <see cref="InnateToolEffects"/>),
    /// so those slots would have nothing left to hold.
    /// </summary>
    private static ToolCrest.SlotInfo[] BuildSlots()
    {
        // Two rings of three. A slot's AttackBinding is what decides the input, so each ring gets one
        // plain slot, one bound to up and one bound to down, laid out symmetrically.
        var slots = new (ToolItemType Type, Vector2 Pos, AttackToolBinding Binding)[]
        {
            (ToolItemType.Red, new Vector2(0f, 2.50f), AttackToolBinding.Up),
            (ToolItemType.Red, new Vector2(-2.17f, -1.25f), AttackToolBinding.Neutral),
            (ToolItemType.Red, new Vector2(2.17f, -1.25f), AttackToolBinding.Down),
            (ToolItemType.Skill, new Vector2(0f, 1.08f), AttackToolBinding.Up),
            (ToolItemType.Skill, new Vector2(-0.94f, -0.54f), AttackToolBinding.Neutral),
            (ToolItemType.Skill, new Vector2(0.94f, -0.54f), AttackToolBinding.Down),
        };

        var result = slots
            .Select(s => new ToolCrest.SlotInfo
            {
                Position = s.Pos,
                Type = s.Type,
                AttackBinding = s.Binding,
                IsLocked = false,
            })
            .ToArray();

        FillNavigation(result);
        LogSpacing(result);
        return result;
    }

    /// <summary>Reports the tightest gap between slots so the layout can be sanity-checked.</summary>
    private static void LogSpacing(ToolCrest.SlotInfo[] slots)
    {
        var tightest = float.MaxValue;
        var pair = string.Empty;
        for (var i = 0; i < slots.Length; i++)
        {
            for (var j = i + 1; j < slots.Length; j++)
            {
                var distance = Vector2.Distance(slots[i].Position, slots[j].Position);
                if (distance < tightest)
                {
                    tightest = distance;
                    pair = $"{slots[i].Type}[{i}]/{slots[j].Type}[{j}]";
                }
            }
        }

        Plugin.Log($"slot layout: {slots.Length} slots, tightest pair {pair} at {tightest:0.00} units");
    }

    /// <summary>
    /// Fills the 4-way navigation indices by picking, for each direction, the slot that lies most
    /// directly that way. Radical deviation from the hand-authored vanilla nav, but correct enough
    /// for a ring layout and it keeps the crest usable with a controller.
    /// </summary>
    private static void FillNavigation(ToolCrest.SlotInfo[] slots)
    {
        var dirs = new (string Name, Vector2 Dir)[]
        {
            ("Up", Vector2.up),
            ("Down", Vector2.down),
            ("Left", Vector2.left),
            ("Right", Vector2.right),
        };

        foreach (var (_, dir) in dirs)
        {
            for (var i = 0; i < slots.Length; i++)
            {
                var best = -1;
                var bestScore = 0.35f;
                for (var j = 0; j < slots.Length; j++)
                {
                    if (i == j)
                    {
                        continue;
                    }

                    var delta = slots[j].Position - slots[i].Position;
                    if (delta.sqrMagnitude < 0.0001f)
                    {
                        continue;
                    }

                    var score = Vector2.Dot(delta.normalized, dir);
                    if (score > bestScore)
                    {
                        bestScore = score;
                        best = j;
                    }
                }

                Assign(slots, i, dir, best);
            }
        }
    }

    private static void Assign(ToolCrest.SlotInfo[] slots, int index, Vector2 dir, int value)
    {
        var slot = slots[index];
        if (dir == Vector2.up)
        {
            slot.NavUpIndex = value;
        }
        else if (dir == Vector2.down)
        {
            slot.NavDownIndex = value;
        }
        else if (dir == Vector2.left)
        {
            slot.NavLeftIndex = value;
        }
        else
        {
            slot.NavRightIndex = value;
        }

        slot.NavUpFallbackIndex = -1;
        slot.NavDownFallbackIndex = -1;
        slot.NavLeftFallbackIndex = -1;
        slot.NavRightFallbackIndex = -1;
        slots[index] = slot;
    }
}
