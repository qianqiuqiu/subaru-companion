import { useEffect, useReducer, useCallback } from "react";
import type { InteractionState, MoodTag, RuntimeOutboundEvent } from "../../shared/contracts";
import { useApi } from "./useApi";

export interface PetState {
  interactionState: InteractionState;
  moodTag: MoodTag;
  hint: string;
}

type Action =
  | { type: "state"; state: InteractionState; moodTag: MoodTag; hint: string }
  | { type: "hint"; hint: string };

const initialState: PetState = {
  interactionState: "idle",
  moodTag: "calm",
  hint: "",
};

const reducer = (state: PetState, action: Action): PetState => {
  switch (action.type) {
    case "state":
      return {
        interactionState: action.state,
        moodTag: action.moodTag,
        hint: action.hint || state.hint,
      };
    case "hint":
      return { ...state, hint: action.hint };
    default:
      return state;
  }
};

export const useRuntimeEvents = () => {
  const api = useApi();
  const [petState, dispatch] = useReducer(reducer, initialState);

  const handleEvent = useCallback((event: RuntimeOutboundEvent) => {
    switch (event.type) {
      case "runtime:state-updated":
        dispatch({
          type: "state",
          state: event.state,
          moodTag: event.moodTag ?? petState.moodTag,
          hint: event.hint ?? "",
        });
        break;
      case "runtime:error-state":
        dispatch({
          type: "state",
          state: "error",
          moodTag: "concerned",
          hint: event.message ?? "Something went wrong.",
        });
        break;
      case "runtime:settings-needed":
        dispatch({
          type: "hint",
          hint: event.message ?? "Please configure settings.",
        });
        break;
    }
    // Audio events are handled by the audio player, not here
  }, [petState.moodTag]);

  useEffect(() => {
    const unsubscribe = api.onRuntimeEvent(handleEvent);
    return unsubscribe;
  }, [api, handleEvent]);

  return petState;
};
