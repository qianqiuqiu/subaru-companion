import type {
  ActiveAppContextEvent,
  ContextEvent,
  PersonaReply
} from "../../shared/contracts";
import type { PersonaEngine } from "../providers/interfaces";

const NAME_PATTERN = /(?:叫我|喊我|称呼我)([^\s，。！？!?,]{1,8})/u;

const normalizePreferredName = (value: string): string =>
  value.replace(/(就好|好了|吧|呀|哦)$/u, "").trim();

const pickAffectTag = (text: string): PersonaReply["affectTag"] => {
  if (/(累|困|熬夜|休息|早点睡)/u.test(text)) {
    return "caring";
  }

  if (/(笑|开心|好玩)/u.test(text)) {
    return "playful";
  }

  if (/(抱歉|对不起|没反应)/u.test(text)) {
    return "apologetic";
  }

  return "warm";
};

const findLatestActiveAppContext = (
  contextEvents: ContextEvent[]
): ActiveAppContextEvent | undefined => {
  for (let index = contextEvents.length - 1; index >= 0; index -= 1) {
    const event = contextEvents[index];
    if (event && event.type === "active_app_context") {
      return event;
    }
  }

  return undefined;
};

export class TemplatePersonaEngine implements PersonaEngine {
  public async generate(input: Parameters<PersonaEngine["generate"]>[0]): Promise<PersonaReply> {
    const extractedName = input.utterance.text.match(NAME_PATTERN)?.[1];
    const normalizedName = extractedName ? normalizePreferredName(extractedName) : undefined;
    const preferredName = normalizedName ?? input.memory.userFacts.preferredName;
    const affectTag = pickAffectTag(input.utterance.text);
    const address = preferredName ? `${preferredName}，` : "";
    const recentSleepContext = input.memory.summary.includes("熬夜") || /熬夜|累|困/u.test(input.utterance.text);
    const activeAppContext = findLatestActiveAppContext(input.contextEvents);
    const hasScreenSnapshot = input.contextEvents.some((event) => event.type === "screen_snapshot");

    let firstSentence = "我有认真在听，你不用急着把心情藏起来。";
    if (affectTag === "caring") {
      firstSentence = "先把肩膀放松一点，我想陪你把今天慢慢收住。";
    } else if (affectTag === "playful") {
      firstSentence = "你这样一说，连桌面上的空气都跟着轻快起来了。";
    } else if (affectTag === "apologetic") {
      firstSentence = "刚刚让你等到了的话，我现在把注意力全拉回来陪你。";
    }

    let continuitySentence = recentSleepContext
      ? "如果今天真的很累，就让我提醒你早点休息，好吗？"
      : "你继续说，我会把重要的小习惯都替你记着。";

    if (hasScreenSnapshot) {
      const focusLabel =
        activeAppContext?.windowTitle ?? activeAppContext?.appName ?? "你眼前的内容";
      continuitySentence = `${focusLabel} 我也会一起留意着，你只管把重点交给我。`;
    }

    const replyText = `${address}${firstSentence}${continuitySentence}`;
    const memoryWrites: PersonaReply["memoryWrites"] = {};

    if (normalizedName) {
      memoryWrites.userFacts = {
        preferredName: normalizedName
      };
    }

    if (recentSleepContext) {
      memoryWrites.summaryNote = "用户近期状态偏疲惫，需要温柔提醒休息。";
    }

    return {
      text: replyText,
      affectTag,
      memoryWrites,
      debugMeta: {
        engine: "template-persona",
        contextEventCount: input.contextEvents.length
      }
    };
  }
}
