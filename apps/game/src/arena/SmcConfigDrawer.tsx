import {
  DEFAULT_SMC_CONFIG,
  LUXALGO_ORIGINAL_SMC_CONFIG,
  type SmcConfig,
  type SmcFvgTimeframe,
  type SmcLabelSize,
  type SmcLineStyle,
  type SmcMode,
  type SmcObFilter,
  type SmcObMitigation,
  type SmcStructureFilter,
  type SmcStyle,
} from './smart-money-concepts.ts';

export interface SmcConfigDrawerProps {
  readonly config: SmcConfig;
  readonly onChange: (next: SmcConfig) => void;
  readonly onClose: () => void;
}

export function SmcConfigDrawer({ config, onChange, onClose }: SmcConfigDrawerProps) {
  const patch = <K extends keyof SmcConfig>(key: K, value: SmcConfig[K]) => {
    onChange({ ...config, [key]: value });
  };

  return (
    <div className="om-smc-drawer" role="dialog" aria-label="Smart Money Concepts Configuration" data-testid="smc-config-drawer">
      <div className="om-smc-drawer-head">
        <div className="om-smc-drawer-title">
          <strong>SMART MONEY CONCEPTS // CONFIG</strong>
          <span>LuxAlgo Pine v5 · 8 Groups</span>
        </div>
        <div className="om-smc-drawer-actions">
          <button
            type="button"
            className="om-smc-preset-btn"
            title="Unified Obsidian Terminal Palette + Full Layers"
            onClick={() => onChange(DEFAULT_SMC_CONFIG)}
          >
            OBSIDIAN FULL
          </button>
          <button
            type="button"
            className="om-smc-preset-btn"
            title="Exact Original LuxAlgo Script Defaults"
            onClick={() => onChange(LUXALGO_ORIGINAL_SMC_CONFIG)}
          >
            LUXALGO ORIG
          </button>
          <button type="button" className="om-smc-close-btn" onClick={onClose} aria-label="Close SMC Settings">
            ✕
          </button>
        </div>
      </div>

      <div className="om-smc-drawer-body">
        {/* 1. SMART MONEY CONCEPTS */}
        <section className="om-smc-group">
          <h4>1. SMART MONEY CONCEPTS</h4>
          <div className="om-smc-field">
            <label>Mode</label>
            <select value={config.mode} onChange={(e) => patch('mode', e.target.value as SmcMode)}>
              <option value="Historical">Historical</option>
              <option value="Present">Present</option>
            </select>
          </div>
          <div className="om-smc-field">
            <label>Style</label>
            <select value={config.style} onChange={(e) => patch('style', e.target.value as SmcStyle)}>
              <option value="Colored">Colored</option>
              <option value="Monochrome">Monochrome</option>
            </select>
          </div>
          <div className="om-smc-field">
            <label>Color Candles</label>
            <button
              type="button"
              className={`om-ind-switch${config.showTrend ? ' is-on' : ''}`}
              onClick={() => patch('showTrend', !config.showTrend)}
            >
              {config.showTrend ? 'ON' : 'OFF'}
            </button>
          </div>
        </section>

        {/* 2. REAL TIME INTERNAL STRUCTURE */}
        <section className="om-smc-group">
          <h4>2. REAL TIME INTERNAL STRUCTURE</h4>
          <div className="om-smc-field">
            <label>Show Internal Structure</label>
            <button
              type="button"
              className={`om-ind-switch${config.showInternals ? ' is-on' : ''}`}
              onClick={() => patch('showInternals', !config.showInternals)}
            >
              {config.showInternals ? 'ON' : 'OFF'}
            </button>
          </div>
          <div className="om-smc-field">
            <label>Bullish Structure</label>
            <div className="om-smc-inline">
              <select
                value={config.showInternalBull}
                onChange={(e) => patch('showInternalBull', e.target.value as SmcStructureFilter)}
              >
                <option value="All">All</option>
                <option value="BOS">BOS</option>
                <option value="CHoCH">CHoCH</option>
              </select>
              <input
                type="color"
                value={config.internalBullColor}
                onChange={(e) => patch('internalBullColor', e.target.value)}
              />
            </div>
          </div>
          <div className="om-smc-field">
            <label>Bearish Structure</label>
            <div className="om-smc-inline">
              <select
                value={config.showInternalBear}
                onChange={(e) => patch('showInternalBear', e.target.value as SmcStructureFilter)}
              >
                <option value="All">All</option>
                <option value="BOS">BOS</option>
                <option value="CHoCH">CHoCH</option>
              </select>
              <input
                type="color"
                value={config.internalBearColor}
                onChange={(e) => patch('internalBearColor', e.target.value)}
              />
            </div>
          </div>
          <div className="om-smc-field">
            <label>Confluence Filter</label>
            <button
              type="button"
              className={`om-ind-switch${config.internalFilterConfluence ? ' is-on' : ''}`}
              onClick={() => patch('internalFilterConfluence', !config.internalFilterConfluence)}
            >
              {config.internalFilterConfluence ? 'ON' : 'OFF'}
            </button>
          </div>
          <div className="om-smc-field">
            <label>Internal Label Size</label>
            <select
              value={config.internalStructureSize}
              onChange={(e) => patch('internalStructureSize', e.target.value as SmcLabelSize)}
            >
              <option value="Tiny">Tiny</option>
              <option value="Small">Small</option>
              <option value="Normal">Normal</option>
            </select>
          </div>
        </section>

        {/* 3. REAL TIME SWING STRUCTURE */}
        <section className="om-smc-group">
          <h4>3. REAL TIME SWING STRUCTURE</h4>
          <div className="om-smc-field">
            <label>Show Swing Structure</label>
            <button
              type="button"
              className={`om-ind-switch${config.showStructure ? ' is-on' : ''}`}
              onClick={() => patch('showStructure', !config.showStructure)}
            >
              {config.showStructure ? 'ON' : 'OFF'}
            </button>
          </div>
          <div className="om-smc-field">
            <label>Bullish Structure</label>
            <div className="om-smc-inline">
              <select
                value={config.showSwingBull}
                onChange={(e) => patch('showSwingBull', e.target.value as SmcStructureFilter)}
              >
                <option value="All">All</option>
                <option value="BOS">BOS</option>
                <option value="CHoCH">CHoCH</option>
              </select>
              <input
                type="color"
                value={config.swingBullColor}
                onChange={(e) => patch('swingBullColor', e.target.value)}
              />
            </div>
          </div>
          <div className="om-smc-field">
            <label>Bearish Structure</label>
            <div className="om-smc-inline">
              <select
                value={config.showSwingBear}
                onChange={(e) => patch('showSwingBear', e.target.value as SmcStructureFilter)}
              >
                <option value="All">All</option>
                <option value="BOS">BOS</option>
                <option value="CHoCH">CHoCH</option>
              </select>
              <input
                type="color"
                value={config.swingBearColor}
                onChange={(e) => patch('swingBearColor', e.target.value)}
              />
            </div>
          </div>
          <div className="om-smc-field">
            <label>Swing Label Size</label>
            <select
              value={config.swingStructureSize}
              onChange={(e) => patch('swingStructureSize', e.target.value as SmcLabelSize)}
            >
              <option value="Tiny">Tiny</option>
              <option value="Small">Small</option>
              <option value="Normal">Normal</option>
            </select>
          </div>
          <div className="om-smc-field">
            <label>Show Swings Points</label>
            <div className="om-smc-inline">
              <button
                type="button"
                className={`om-ind-switch${config.showSwings ? ' is-on' : ''}`}
                onClick={() => patch('showSwings', !config.showSwings)}
              >
                {config.showSwings ? 'ON' : 'OFF'}
              </button>
              <input
                type="number"
                min={5}
                max={120}
                value={config.swingsLength}
                onChange={(e) => patch('swingsLength', Math.max(5, Math.min(120, Number(e.target.value) || 10)))}
              />
            </div>
          </div>
          <div className="om-smc-field">
            <label>Show Strong/Weak High/Low</label>
            <button
              type="button"
              className={`om-ind-switch${config.showHighLowSwings ? ' is-on' : ''}`}
              onClick={() => patch('showHighLowSwings', !config.showHighLowSwings)}
            >
              {config.showHighLowSwings ? 'ON' : 'OFF'}
            </button>
          </div>
        </section>

        {/* 4. ORDER BLOCKS */}
        <section className="om-smc-group">
          <h4>4. ORDER BLOCKS</h4>
          <div className="om-smc-field">
            <label>Internal Order Blocks</label>
            <div className="om-smc-inline">
              <button
                type="button"
                className={`om-ind-switch${config.showInternalOrderBlocks ? ' is-on' : ''}`}
                onClick={() => patch('showInternalOrderBlocks', !config.showInternalOrderBlocks)}
              >
                {config.showInternalOrderBlocks ? 'ON' : 'OFF'}
              </button>
              <input
                type="number"
                min={1}
                max={20}
                value={config.internalOrderBlocksSize}
                onChange={(e) =>
                  patch('internalOrderBlocksSize', Math.max(1, Math.min(20, Number(e.target.value) || 5)))
                }
              />
            </div>
          </div>
          <div className="om-smc-field">
            <label>Swing Order Blocks</label>
            <div className="om-smc-inline">
              <button
                type="button"
                className={`om-ind-switch${config.showSwingOrderBlocks ? ' is-on' : ''}`}
                onClick={() => patch('showSwingOrderBlocks', !config.showSwingOrderBlocks)}
              >
                {config.showSwingOrderBlocks ? 'ON' : 'OFF'}
              </button>
              <input
                type="number"
                min={1}
                max={20}
                value={config.swingOrderBlocksSize}
                onChange={(e) =>
                  patch('swingOrderBlocksSize', Math.max(1, Math.min(20, Number(e.target.value) || 5)))
                }
              />
            </div>
          </div>
          <div className="om-smc-field">
            <label>Order Block Filter</label>
            <select
              value={config.orderBlockFilter}
              onChange={(e) => patch('orderBlockFilter', e.target.value as SmcObFilter)}
            >
              <option value="Atr">Atr</option>
              <option value="Cumulative Mean Range">Cumulative Mean Range</option>
            </select>
          </div>
          <div className="om-smc-field">
            <label>OB Max Age (s, 0=∞)</label>
            <input
              type="number"
              min={0}
              max={300}
              value={config.orderBlockMaxAgeBars ?? 45}
              onChange={(e) =>
                patch('orderBlockMaxAgeBars', Math.max(0, Math.min(300, Number(e.target.value) || 0)))
              }
            />
          </div>
          <div className="om-smc-field">
            <label>Order Block Mitigation</label>
            <select
              value={config.orderBlockMitigation}
              onChange={(e) => patch('orderBlockMitigation', e.target.value as SmcObMitigation)}
            >
              <option value="Close">Close</option>
              <option value="High/Low">High/Low</option>
            </select>
          </div>
          <div className="om-smc-field">
            <label>Internal Bull / Bear OB</label>
            <div className="om-smc-inline">
              <input
                type="color"
                value={config.internalBullishOrderBlockColor}
                onChange={(e) => patch('internalBullishOrderBlockColor', e.target.value)}
              />
              <input
                type="color"
                value={config.internalBearishOrderBlockColor}
                onChange={(e) => patch('internalBearishOrderBlockColor', e.target.value)}
              />
            </div>
          </div>
          <div className="om-smc-field">
            <label>Swing Bull / Bear OB</label>
            <div className="om-smc-inline">
              <input
                type="color"
                value={config.swingBullishOrderBlockColor}
                onChange={(e) => patch('swingBullishOrderBlockColor', e.target.value)}
              />
              <input
                type="color"
                value={config.swingBearishOrderBlockColor}
                onChange={(e) => patch('swingBearishOrderBlockColor', e.target.value)}
              />
            </div>
          </div>
        </section>

        {/* 5. EQH / EQL */}
        <section className="om-smc-group">
          <h4>5. EQH / EQL</h4>
          <div className="om-smc-field">
            <label>Equal High/Low</label>
            <button
              type="button"
              className={`om-ind-switch${config.showEqualHighsLows ? ' is-on' : ''}`}
              onClick={() => patch('showEqualHighsLows', !config.showEqualHighsLows)}
            >
              {config.showEqualHighsLows ? 'ON' : 'OFF'}
            </button>
          </div>
          <div className="om-smc-field">
            <label>Bars Confirmation</label>
            <input
              type="number"
              min={1}
              max={30}
              value={config.equalHighsLowsLength}
              onChange={(e) => patch('equalHighsLowsLength', Math.max(1, Math.min(30, Number(e.target.value) || 3)))}
            />
          </div>
          <div className="om-smc-field">
            <label>Threshold (0–0.5)</label>
            <input
              type="number"
              min={0}
              max={0.5}
              step={0.05}
              value={config.equalHighsLowsThreshold}
              onChange={(e) =>
                patch('equalHighsLowsThreshold', Math.max(0, Math.min(0.5, Number(e.target.value) || 0)))
              }
            />
          </div>
          <div className="om-smc-field">
            <label>Label Size</label>
            <select
              value={config.equalHighsLowsSize}
              onChange={(e) => patch('equalHighsLowsSize', e.target.value as SmcLabelSize)}
            >
              <option value="Tiny">Tiny</option>
              <option value="Small">Small</option>
              <option value="Normal">Normal</option>
            </select>
          </div>
        </section>

        {/* 6. FAIR VALUE GAPS */}
        <section className="om-smc-group">
          <h4>6. FAIR VALUE GAPS</h4>
          <div className="om-smc-field">
            <label>Fair Value Gaps</label>
            <button
              type="button"
              className={`om-ind-switch${config.showFairValueGaps ? ' is-on' : ''}`}
              onClick={() => patch('showFairValueGaps', !config.showFairValueGaps)}
            >
              {config.showFairValueGaps ? 'ON' : 'OFF'}
            </button>
          </div>
          <div className="om-smc-field">
            <label>Auto Threshold</label>
            <button
              type="button"
              className={`om-ind-switch${config.fairValueGapsThreshold ? ' is-on' : ''}`}
              onClick={() => patch('fairValueGapsThreshold', !config.fairValueGapsThreshold)}
            >
              {config.fairValueGapsThreshold ? 'ON' : 'OFF'}
            </button>
          </div>
          <div className="om-smc-field">
            <label>Timeframe</label>
            <select
              value={config.fairValueGapsTimeframe}
              onChange={(e) => patch('fairValueGapsTimeframe', e.target.value as SmcFvgTimeframe)}
            >
              <option value="">Chart (1s)</option>
              <option value="5s">5s</option>
              <option value="15s">15s</option>
              <option value="1m">1m</option>
              <option value="5m">5m</option>
            </select>
          </div>
          <div className="om-smc-field">
            <label>Bullish / Bearish FVG</label>
            <div className="om-smc-inline">
              <input
                type="color"
                value={config.fairValueGapsBullColor}
                onChange={(e) => patch('fairValueGapsBullColor', e.target.value)}
              />
              <input
                type="color"
                value={config.fairValueGapsBearColor}
                onChange={(e) => patch('fairValueGapsBearColor', e.target.value)}
              />
            </div>
          </div>
          <div className="om-smc-field">
            <label>Extend FVG</label>
            <input
              type="number"
              min={0}
              max={60}
              value={config.fairValueGapsExtend}
              onChange={(e) => patch('fairValueGapsExtend', Math.max(0, Math.min(60, Number(e.target.value) || 0)))}
            />
          </div>
          <div className="om-smc-field">
            <label>FVG Max Age (s, 0=∞)</label>
            <input
              type="number"
              min={0}
              max={180}
              value={config.fvgMaxAgeBars ?? 30}
              onChange={(e) =>
                patch('fvgMaxAgeBars', Math.max(0, Math.min(180, Number(e.target.value) || 0)))
              }
            />
          </div>
          <div className="om-smc-field">
            <label>Combat Flow FX (FVG/OB)</label>
            <button
              type="button"
              className={`om-ind-switch${config.showCombatFx !== false ? ' is-on' : ''}`}
              onClick={() => patch('showCombatFx', config.showCombatFx === false)}
            >
              {config.showCombatFx !== false ? 'ON' : 'OFF'}
            </button>
          </div>
        </section>

        {/* 7. HIGHS & LOWS MTF */}
        <section className="om-smc-group">
          <h4>7. HIGHS &amp; LOWS MTF</h4>
          {(
            [
              ['1m (P1MH/L)', 'showMtf1mLevels', 'mtf1mLevelsStyle', 'mtf1mLevelsColor'],
              ['Daily (PDH/L)', 'showDailyLevels', 'dailyLevelsStyle', 'dailyLevelsColor'],
              ['Weekly (PWH/L)', 'showWeeklyLevels', 'weeklyLevelsStyle', 'weeklyLevelsColor'],
              ['Monthly (PMH/L)', 'showMonthlyLevels', 'monthlyLevelsStyle', 'monthlyLevelsColor'],
            ] as const
          ).map(([title, showKey, styleKey, colorKey]) => (
            <div className="om-smc-field" key={showKey}>
              <label>{title}</label>
              <div className="om-smc-inline">
                <button
                  type="button"
                  className={`om-ind-switch${config[showKey] ? ' is-on' : ''}`}
                  onClick={() => patch(showKey, !config[showKey])}
                >
                  {config[showKey] ? 'ON' : 'OFF'}
                </button>
                <select
                  value={config[styleKey]}
                  onChange={(e) => patch(styleKey, e.target.value as SmcLineStyle)}
                >
                  <option value="Solid">⎯⎯⎯</option>
                  <option value="Dashed">----</option>
                  <option value="Dotted">····</option>
                </select>
                <input
                  type="color"
                  value={config[colorKey]}
                  onChange={(e) => patch(colorKey, e.target.value)}
                />
              </div>
            </div>
          ))}
        </section>

        {/* 8. PREMIUM & DISCOUNT ZONES */}
        <section className="om-smc-group">
          <h4>8. PREMIUM &amp; DISCOUNT ZONES</h4>
          <div className="om-smc-field">
            <label>Premium/Discount Zones</label>
            <button
              type="button"
              className={`om-ind-switch${config.showPremiumDiscountZones ? ' is-on' : ''}`}
              onClick={() => patch('showPremiumDiscountZones', !config.showPremiumDiscountZones)}
            >
              {config.showPremiumDiscountZones ? 'ON' : 'OFF'}
            </button>
          </div>
          <div className="om-smc-field">
            <label>Prem / Eq / Disc</label>
            <div className="om-smc-inline">
              <input
                type="color"
                title="Premium Zone"
                value={config.premiumZoneColor}
                onChange={(e) => patch('premiumZoneColor', e.target.value)}
              />
              <input
                type="color"
                title="Equilibrium Zone"
                value={config.equilibriumZoneColor}
                onChange={(e) => patch('equilibriumZoneColor', e.target.value)}
              />
              <input
                type="color"
                title="Discount Zone"
                value={config.discountZoneColor}
                onChange={(e) => patch('discountZoneColor', e.target.value)}
              />
            </div>
          </div>
        </section>
      </div>
    </div>
  );
}
