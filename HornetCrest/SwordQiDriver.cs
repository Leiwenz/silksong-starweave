using System.Collections;
using System.Collections.Generic;
using UnityEngine;

namespace HornetCrest;

/// <summary>
/// Our own replacement for the game's <see cref="NailSlashTravel"/>.
///
/// The game's component cannot be reused here: it would have to be added to the Wanderer slash
/// objects, which are shared with the real Wanderer crest, and its OnDestroy never unsubscribes from
/// <c>NailSlash.AttackStarting</c>, so removing it would leave a dangling delegate behind.
///
/// This driver does the same job plus the part the Wanderer's animation cannot provide. A Wanderer
/// swing runs its two animation events inside about a tenth of a second: event 1 enables the hitbox,
/// event 2 disables it, and the completed animation then hides the sprite. That is correct for a
/// melee arc, but it kills a flying wave, so the driver holds the hitbox and the sprite open for the
/// whole flight.
/// </summary>
internal sealed class SwordQiDriver : MonoBehaviour
{
    /// <summary>Travel distance in the slash object's local space.</summary>
    public Vector2 Distance;

    /// <summary>Seconds the wave takes to reach full distance.</summary>
    public float Duration = 0.25f;

    private NailSlash? _slash;
    private Vector3 _restPosition;
    private Coroutine? _running;

    private void Awake()
    {
        _slash = GetComponent<NailSlash>();
        _restPosition = transform.localPosition;
        if (_slash != null)
        {
            _slash.AttackStarting += OnSlashStarting;
        }

        Plugin.Log($"swordqi: driver on '{name}' rest=({_restPosition.x:0.00},{_restPosition.y:0.00})");
    }

    private void OnDestroy()
    {
        if (_slash != null)
        {
            _slash.AttackStarting -= OnSlashStarting;
        }
    }

    /// <summary>Puts the slash back where it belongs; called when our crest is unequipped.</summary>
    public void Restore()
    {
        if (_running != null)
        {
            StopCoroutine(_running);
            _running = null;
        }

        if (transform != null)
        {
            transform.localPosition = _restPosition;
        }
    }

    private void OnSlashStarting()
    {
        // The slash stays where the last wave left it, so reset before every swing.
        transform.localPosition = _restPosition;

        if (_running != null)
        {
            StopCoroutine(_running);
        }

        _running = StartCoroutine(Travel());
    }

    private IEnumerator Travel()
    {
        var slash = _slash;
        var damager = slash != null ? slash.EnemyDamager : null;
        var rest = _restPosition;
        var to = rest + new Vector3(Distance.x, Distance.y, 0f);
        var alreadyHit = new List<Collider2D>();

        // StartCoroutine runs this body up to the first yield inside AttackStarting, which fires
        // BEFORE the game calls StartDamage() for the new swing. Whatever is in damagedColliders at
        // this moment is therefore the previous swing's hit list; carrying it over would make those
        // enemies immune for the whole new swing, which reads as the attack doing nothing.
        var stale = damager != null ? new List<Collider2D>(damager.damagedColliders) : new List<Collider2D>();

        if (Duration <= 0f || Distance.sqrMagnitude < 0.0001f)
        {
            _running = null;
            yield break;
        }

        var elapsed = 0f;
        while (elapsed < Duration)
        {
            if (slash != null)
            {
                slash.SetCollidersActive(true);
                if (slash.mesh != null)
                {
                    slash.mesh.enabled = true;
                }
            }

            if (damager != null)
            {
                // The swing's own EndDamage clears the "already hit" set midway through the flight;
                // carry this swing's own hits over so one swing still hits each enemy exactly once.
                foreach (var collider in damager.damagedColliders)
                {
                    if (!stale.Contains(collider) && !alreadyHit.Contains(collider))
                    {
                        alreadyHit.Add(collider);
                    }
                }

                foreach (var collider in alreadyHit)
                {
                    damager.damagedColliders.Add(collider);
                }
            }

            elapsed += Time.deltaTime;
            transform.localPosition = Vector3.Lerp(rest, to, Mathf.Clamp01(elapsed / Duration));
            yield return null;
        }

        // The wave expires: it stops hitting and stops being drawn.
        transform.localPosition = rest;
        if (slash != null)
        {
            slash.SetCollidersActive(false);
            if (slash.mesh != null)
            {
                slash.mesh.enabled = false;
            }
        }

        _running = null;
    }
}
