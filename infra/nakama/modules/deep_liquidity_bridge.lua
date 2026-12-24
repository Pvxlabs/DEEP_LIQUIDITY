-- ADR-0005 Server-to-Server RPC Bridge for DEEP//LIQUIDITY NakamaRuntimeAdapter.
local nk = require("nakama")

local function decode_payload(payload)
  if payload == nil or payload == "" then
    return {}
  end
  local ok, decoded = pcall(nk.json_decode, payload)
  if not ok or type(decoded) ~= "table" then
    return {}
  end
  return decoded
end

local function rpc_bind_match(context, payload)
  local req = decode_payload(payload)
  local match_id = nk.match_create("deep_room", {
    deep_session_id = req.deep_session_id or "",
    room_label = req.room_label or "DEEP_ROOM",
  })
  return nk.json_encode({ match_id = match_id })
end

local function rpc_unbind_match(context, payload)
  local req = decode_payload(payload)
  if req.match_id == nil or req.match_id == "" then
    return nk.json_encode({ unbound = false })
  end
  local ok, result = pcall(nk.match_signal, req.match_id, nk.json_encode({ op = "unbind" }))
  if not ok then
    return nk.json_encode({ unbound = true, already_closed = true })
  end
  return result
end

local function rpc_publish_projection(context, payload)
  local req = decode_payload(payload)
  req.op = "publish_projection"
  return nk.match_signal(req.match_id, nk.json_encode(req))
end

local function rpc_emit_tick(context, payload)
  local req = decode_payload(payload)
  req.op = "emit_tick"
  return nk.match_signal(req.match_id, nk.json_encode(req))
end

local function rpc_record_presence(context, payload)
  local req = decode_payload(payload)
  req.op = "record_presence"
  return nk.match_signal(req.match_id, nk.json_encode(req))
end

local function rpc_list_presence(context, payload)
  local req = decode_payload(payload)
  return nk.match_signal(req.match_id, nk.json_encode({ op = "list_presence" }))
end

local function rpc_revoke_session(context, payload)
  local req = decode_payload(payload)
  return nk.json_encode({
    revoked = true,
    deep_user_id = req.deep_user_id or "",
    deep_session_id = req.deep_session_id or "",
  })
end

nk.register_rpc(rpc_bind_match, "deep_bind_match")
nk.register_rpc(rpc_unbind_match, "deep_unbind_match")
nk.register_rpc(rpc_publish_projection, "deep_publish_projection")
nk.register_rpc(rpc_emit_tick, "deep_emit_tick")
nk.register_rpc(rpc_record_presence, "deep_record_presence")
nk.register_rpc(rpc_list_presence, "deep_list_presence")
nk.register_rpc(rpc_revoke_session, "deep_revoke_session")
