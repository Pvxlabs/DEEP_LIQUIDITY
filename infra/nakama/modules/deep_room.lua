-- ADR-0005 Transport-only Nakama Match Handler for DEEP//LIQUIDITY.
-- Never writes to DEEP business tables and never mutates authoritative gameplay state.
local nk = require("nakama")

local M = {}

function M.match_init(context, params)
  local state = {
    deep_session_id = params.deep_session_id or "",
    room_label = params.room_label or "DEEP_ROOM",
    last_revision = 0,
    last_tick = 0,
    presences = {},
    envelopes_delivered = 0,
  }
  local tick_rate = 1
  local label = nk.json_encode({
    deep_session_id = state.deep_session_id,
    room_label = state.room_label,
  })
  return state, tick_rate, label
end

function M.match_join_attempt(context, dispatcher, tick, state, presence, metadata)
  return state, true
end

function M.match_join(context, dispatcher, tick, state, presences)
  return state
end

function M.match_leave(context, dispatcher, tick, state, presences)
  return state
end

function M.match_loop(context, dispatcher, tick, state, messages)
  return state
end

function M.match_terminate(context, dispatcher, tick, state, grace_seconds)
  return state
end

function M.match_signal(context, dispatcher, tick, state, data)
  local ok, cmd = pcall(nk.json_decode, data)
  if not ok or type(cmd) ~= "table" then
    return state, nk.json_encode({ error = "invalid_signal_payload" })
  end

  local op = cmd.op
  if op == "publish_projection" then
    local rev = tonumber(cmd.state_revision) or 0
    if rev <= state.last_revision then
      return state, nk.json_encode({ delivered = false, reason = "stale_revision" })
    end
    state.last_revision = rev
    state.envelopes_delivered = state.envelopes_delivered + 1
    dispatcher.broadcast_message(1, nk.json_encode(cmd), nil, nil, true)
    return state, nk.json_encode({
      delivered = true,
      state_revision = rev,
      envelopes_delivered = state.envelopes_delivered,
      committed_gameplay_result = false,
    })
  elseif op == "emit_tick" then
    local seq = tonumber(cmd.signal_sequence) or 0
    if seq <= state.last_tick then
      return state, nk.json_encode({
        scheduled = false,
        duplicate_or_stale = true,
        authoritative = false,
      })
    end
    state.last_tick = seq
    return state, nk.json_encode({
      scheduled = true,
      signal_sequence = seq,
      authoritative = false,
    })
  elseif op == "record_presence" then
    local deep_user_id = tostring(cmd.deep_user_id or "")
    state.presences[deep_user_id] = {
      match_id = context.match_id,
      deep_user_id = deep_user_id,
      nakama_user_id = tostring(cmd.nakama_user_id or ""),
      state = tostring(cmd.state or "CONNECTED"),
      observed_at = tostring(cmd.observed_at or ""),
    }
    return state, nk.json_encode({ ok = true })
  elseif op == "list_presence" then
    local items = {}
    for _, snap in pairs(state.presences) do
      table.insert(items, snap)
    end
    return state, nk.json_encode({ presences = items })
  elseif op == "unbind" then
    return nil, nk.json_encode({ unbound = true })
  end

  return state, nk.json_encode({ error = "unknown_op" })
end

return M
