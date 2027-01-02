import { useMemo, useReducer } from "react";
import {
  FLAME_ACTIONS,
  FlameDispatchContext,
  FlameStateContext,
  flameReducer,
  initialFlameState,
} from "./flameStoreContext.js";

export function FlameStoreProvider({ children }) {
  const [state, dispatch] = useReducer(flameReducer, initialFlameState);

  const actions = useMemo(
    () => ({
      hydrateTelemetry: (payload) =>
        dispatch({ type: FLAME_ACTIONS.HYDRATE_TELEMETRY, payload }),
      setStatus: (status) =>
        dispatch({ type: FLAME_ACTIONS.SET_STATUS, payload: status }),
      setUseMock: (useMock) =>
        dispatch({ type: FLAME_ACTIONS.SET_USE_MOCK, payload: useMock }),
      patchAggregates: (payload) =>
        dispatch({ type: FLAME_ACTIONS.AGGREGATES_PATCH, payload }),
      receiveFrame: (frame) =>
        dispatch({ type: FLAME_ACTIONS.FRAME_RECEIVED, payload: frame }),
      receiveAlert: (alert) =>
        dispatch({ type: FLAME_ACTIONS.ALERT_RECEIVED, payload: alert }),
      clearAlerts: () => dispatch({ type: FLAME_ACTIONS.CLEAR_ALERTS }),
      receiveHangDump: (hangDump) =>
        dispatch({ type: FLAME_ACTIONS.HANG_DUMP_RECEIVED, payload: hangDump }),
      clearHangDumps: () =>
        dispatch({ type: FLAME_ACTIONS.CLEAR_HANG_DUMPS }),
      toggleDiffMode: (value) =>
        dispatch({ type: FLAME_ACTIONS.TOGGLE_DIFF_MODE, payload: value }),
      resetStream: () => dispatch({ type: FLAME_ACTIONS.RESET_STREAM }),
    }),
    []
  );

  return (
    <FlameStateContext.Provider value={state}>
      <FlameDispatchContext.Provider value={actions}>
        {children}
      </FlameDispatchContext.Provider>
    </FlameStateContext.Provider>
  );
}