// @ts-check
'use strict';
/* Loading and saving the project through a storage adapter (localStorage in a browser, the
 * Application Support file in the macOS app).
 *
 * Safety rules:
 *  - A project that needs migration (or cannot be read) is backed up BEFORE anything is written.
 *    If the backup cannot be made, saving is disabled for the session so the original is untouched.
 *  - Unreadable or unsupported files are never silently replaced: they are backed up and reported.
 *  - Derived results are never saved; only inputs, components, cases, settings and metadata. */
var Persistence = (function () {
  /** @typedef {import('./types').DesignStateV3} DesignStateV3 */
  /**
   * @typedef {{
   *   read(): string | null,
   *   write(text: string): void,
   *   backup(text: string, label: string): string,
   * }} Store  backup() returns a human-readable location, or throws if it could not be made.
   */
  const req = typeof module === 'object' && module.exports;
  /** @type {typeof import('./schema.js')} */
  const Schema = req ? require('./schema.js') : /** @type {any} */ (globalThis).Schema;
  /** @type {typeof import('./defaults.js')} */
  const Defaults = req ? require('./defaults.js') : /** @type {any} */ (globalThis).Defaults;

  /**
   * @typedef {{
   *   state: DesignStateV3, from: number | null, changes: string[],
   *   backup: string | null, persistAllowed: boolean,
   *   level: 'info' | 'warn' | 'error' | null, message: string | null,
   * }} LoadResult
   */

  /** @param {Store} store @param {string} [now] @returns {LoadResult} */
  function load(store, now) {
    const t = now || new Date().toISOString();
    const text = store.read();
    if (text === null || text === '') {
      return { state: Defaults.state(t), from: null, changes: [], backup: null, persistAllowed: true, level: null, message: null };
    }
    /** @type {unknown} */
    let raw;
    try { raw = JSON.parse(text); } catch (e) {
      return rescue(store, text, t, 'unreadable', 'The saved project could not be read (invalid JSON).');
    }
    const v = Schema.detect(raw);
    if (v === 3) {
      const r = Schema.migrate(raw, t);
      return { state: r.state, from: 3, changes: [], backup: null, persistAllowed: true, level: null, message: null };
    }
    if (v !== 2) return rescue(store, text, t, `schema${v}`, `The saved project has an unsupported format (version ${v || 'unknown'}).`);

    let backup;
    try { backup = store.backup(text, 'schema2'); } catch (e) {
      const r = Schema.migrate(raw, t);
      return {
        state: r.state, from: 2, changes: r.changes, backup: null, persistAllowed: false, level: 'error',
        message: 'Your v2 project was migrated in memory, but a backup could not be created, so nothing will be saved this session. Export the project with "Save as…" to keep your work.',
      };
    }
    const r = Schema.migrate(raw, t);
    return {
      state: r.state, from: 2, changes: r.changes, backup, persistAllowed: true, level: 'info',
      message: `Project upgraded from schema v2 to v3 (angles now stored in radians; MTOW separated from the analysis mass). The original was backed up to ${backup}.`,
    };
  }

  /** Unreadable or unsupported data: back it up and start from defaults without overwriting unless the backup worked.
   * @param {Store} store @param {string} text @param {string} t @param {string} label @param {string} why @returns {LoadResult} */
  function rescue(store, text, t, label, why) {
    let backup = null;
    try { backup = store.backup(text, label); } catch (e) { backup = null; }
    return {
      state: Defaults.state(t), from: null, changes: [], backup, persistAllowed: backup !== null, level: 'error',
      message: backup
        ? `${why} It was backed up to ${backup}; the app started a new project.`
        : `${why} It could not be backed up, so the app will not save over it this session.`,
    };
  }

  /** Serialise only the authoritative project data. @param {DesignStateV3} state @param {string} [now] */
  function serialize(state, now) {
    const s = /** @type {DesignStateV3} */ (JSON.parse(JSON.stringify(state)));
    s.project.modified = now || new Date().toISOString();
    return JSON.stringify(s);
  }

  /**
   * Import a project file (Open…). Supports v2 and v3; the caller should keep the current project if this throws.
   * @param {string} text @param {string} [now]
   */
  function importText(text, now) {
    /** @type {unknown} */
    let raw;
    try { raw = JSON.parse(text); } catch (e) { throw new Schema.MigrationError('E_JSON', 'The file is not valid JSON.'); }
    return Schema.migrate(raw, now);
  }

  /** localStorage adapter. Backups are kept under their own keys and never overwritten.
   * @param {Storage} ls @param {string} [key] @returns {Store} */
  function localStore(ls, key) {
    const k = key || 'hermes-state';
    return {
      read: () => ls.getItem(k),
      write: text => ls.setItem(k, text),
      backup: (text, label) => {
        const bk = `${k}-backup-${label}-${new Date().toISOString().replace(/[:.]/g, '-')}`;
        ls.setItem(bk, text);
        if (ls.getItem(bk) !== text) throw new Error('backup verification failed');
        return `browser storage key "${bk}"`;
      },
    };
  }

  return { load, serialize, importText, localStore };
})();
if (typeof module === 'object' && module.exports) module.exports = Persistence;
