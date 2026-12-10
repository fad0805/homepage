"use client";

import {
  FormEvent,
  KeyboardEvent,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";

import { Pagination } from "@/components/pagination";
import { apiFetch } from "@/lib/api";
import { formatDateTime } from "@/lib/datetime";
import {
  flipCoin,
  formatCoinMemo,
  formatDiceMemo,
  formatMessageMemo,
  MEMO_GAME_DICE_MAX_COUNT,
  MEMO_GAME_DICE_MAX_SIDES,
  MEMO_GAME_MESSAGE_ITEM_MAX_LENGTH,
  MEMO_GAME_MESSAGE_MAX_ITEMS,
  MEMO_GAME_MESSAGE_MAX_LENGTH,
  MEMO_GAME_TITLE_MAX_LENGTH,
  parseDiceNotation,
  parseMessageOptions,
  pickRandom,
  rollDice,
} from "@/lib/memo-games";
import { toggleNoteCheckLine } from "@/lib/note-markdown";

import { MemoContent } from "./memo-content";

import "@/public/styles/memo.scss";

const MEMOS_PER_PAGE = 20;
const MEMO_REFRESH_INTERVAL_MS = 60_000;
const MEMO_GAME_MESSAGES_STORAGE_KEY = "memo-game-messages-v1";
const MEMO_GAME_TITLE_STORAGE_KEY = "memo-game-title-v1";

type GameKey = "message" | "dice" | "coin";

const GAME_BUTTONS: {
  key: GameKey;
  label: string;
  title: string;
  instant?: boolean;
}[] = [
  { key: "message", label: "🎯", title: "메시지 뽑기" },
  { key: "dice", label: "🎲", title: "주사위" },
  { key: "coin", label: "🪙", title: "동전던지기", instant: true },
];

interface Memo {
  id: number;
  content: string;
  pinned: boolean;
  created_at: string;
  updated_at: string;
}

function sortMemos(items: Memo[]) {
  return [...items].sort((a, b) => {
    if (a.pinned !== b.pinned) return a.pinned ? -1 : 1;
    return a.pinned ? a.id - b.id : b.id - a.id;
  });
}

function resizeTextarea(element: HTMLTextAreaElement | null) {
  if (!element) return;

  const maxHeight = 144;
  element.style.height = "auto";
  element.style.height = `${Math.min(element.scrollHeight, maxHeight)}px`;
  element.style.overflowY =
    element.scrollHeight > maxHeight ? "auto" : "hidden";
}

export default function MemoClient({ username }: { username: string }) {
  const [memos, setMemos] = useState<Memo[]>([]);
  const [newContent, setNewContent] = useState("");
  const [editingId, setEditingId] = useState<number | null>(null);
  const [editContent, setEditContent] = useState("");
  const [page, setPage] = useState(1);
  const newMemoRef = useRef<HTMLTextAreaElement>(null);
  const editMemoRef = useRef<HTMLTextAreaElement>(null);
  const gameMessageRef = useRef<HTMLTextAreaElement>(null);
  const gameTitleRef = useRef<HTMLInputElement>(null);
  const gameDiceRef = useRef<HTMLInputElement>(null);
  const [loading, setLoading] = useState(true);
  const [creating, setCreating] = useState(false);
  const [savingId, setSavingId] = useState<number | null>(null);
  const [deletingId, setDeletingId] = useState<number | null>(null);
  const [pinningId, setPinningId] = useState<number | null>(null);
  const [checkSavingId, setCheckSavingId] = useState<number | null>(null);
  const checkSavingRef = useRef<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [activeGame, setActiveGame] = useState<GameKey | null>(null);
  const [gameSaving, setGameSaving] = useState(false);
  const [gameSaveError, setGameSaveError] = useState<string | null>(null);
  const [gameRetryContent, setGameRetryContent] = useState<string | null>(
    null,
  );
  const [messageInput, setMessageInput] = useState("");
  const [messageTitle, setMessageTitle] = useState("");
  const [diceInput, setDiceInput] = useState("2d6");
  const messageStorageKey = `${MEMO_GAME_MESSAGES_STORAGE_KEY}:${username}`;
  const messageTitleStorageKey = `${MEMO_GAME_TITLE_STORAGE_KEY}:${username}`;

  useEffect(() => {
    let cancelled = false;

    apiFetch<Memo[]>("/api/memos", { cache: "no-store" })
      .then((data) => {
        if (!cancelled) setMemos(sortMemos(data));
      })
      .catch((reason) => {
        if (cancelled) return;
        setError(
          reason instanceof Error
            ? reason.message
            : "주석을 불러오지 못했습니다.",
        );
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    if (loading) return;

    const refresh = () => {
      if (
        document.visibilityState === "hidden" ||
        checkSavingRef.current !== null
      ) {
        return;
      }

      apiFetch<Memo[]>("/api/memos", { cache: "no-store" })
        .then((data) => setMemos(sortMemos(data)))
        .catch(() => {
          // A transient refresh failure should not clear the current list.
        });
    };

    const timer = window.setInterval(
      refresh,
      MEMO_REFRESH_INTERVAL_MS,
    );
    document.addEventListener("visibilitychange", refresh);

    return () => {
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", refresh);
    };
  }, [loading]);

  useEffect(() => {
    resizeTextarea(newMemoRef.current);
  }, [newContent]);

  useEffect(() => {
    resizeTextarea(editMemoRef.current);
  }, [editContent, editingId]);

  useEffect(() => {
    try {
      const stored = window.localStorage.getItem(messageStorageKey);
      if (stored) {
        setMessageInput(stored.slice(0, MEMO_GAME_MESSAGE_MAX_LENGTH));
      }

      const storedTitle = window.localStorage.getItem(messageTitleStorageKey);
      if (storedTitle) {
        setMessageTitle(storedTitle.slice(0, MEMO_GAME_TITLE_MAX_LENGTH));
      }
    } catch {
      // Local storage can be unavailable in private or restricted contexts.
    }
  }, [messageStorageKey, messageTitleStorageKey]);

  useEffect(() => {
    if (activeGame === "message") gameTitleRef.current?.focus();
    if (activeGame === "dice") gameDiceRef.current?.focus();
  }, [activeGame]);

  const handleMemoKeyDown = (
    event: KeyboardEvent<HTMLTextAreaElement>,
  ) => {
    if (event.nativeEvent.isComposing) return;

    if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) {
      event.preventDefault();
      event.currentTarget.form?.requestSubmit();
    }
  };

  const pinnedMemos = useMemo(
    () => memos.filter((memo) => memo.pinned),
    [memos],
  );
  const unpinnedMemos = useMemo(
    () => memos.filter((memo) => !memo.pinned),
    [memos],
  );
  const totalPages = Math.max(
    1,
    Math.ceil(unpinnedMemos.length / MEMOS_PER_PAGE),
  );
  const currentPage = Math.min(page, totalPages);
  const visibleMemos = useMemo(
    () =>
      unpinnedMemos.slice(
        (currentPage - 1) * MEMOS_PER_PAGE,
        currentPage * MEMOS_PER_PAGE,
      ),
    [currentPage, unpinnedMemos],
  );
  const messageOptions = useMemo(
    () => parseMessageOptions(messageInput),
    [messageInput],
  );
  const diceSpec = useMemo(
    () => parseDiceNotation(diceInput),
    [diceInput],
  );
  const messageCount = messageOptions.length;
  const messageTooMany = messageCount > MEMO_GAME_MESSAGE_MAX_ITEMS;
  const messageTooLong = messageOptions.some(
    (option) => option.length > MEMO_GAME_MESSAGE_ITEM_MAX_LENGTH,
  );
  const canDrawMessage =
    messageCount >= 2 && !messageTooMany && !messageTooLong;
  const diceInvalid = diceInput.trim().length > 0 && !diceSpec;
  const activeGameMeta = activeGame
    ? GAME_BUTTONS.find((game) => game.key === activeGame)
    : null;

  const createMemo = async (content: string) => {
    const data = await apiFetch<Memo>("/api/memos", {
      method: "POST",
      body: JSON.stringify({ content }),
    });
    setMemos((previous) => sortMemos([data, ...previous]));
    setPage(1);
    return data;
  };

  const handleCreate = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();

    if (!newContent.trim() || creating || gameSaving) return;

    setCreating(true);
    setError(null);

    try {
      await createMemo(newContent);
      setNewContent("");
    } catch (reason) {
      setError(
        reason instanceof Error
          ? reason.message
          : "주석을 추가하지 못했습니다.",
      );
    } finally {
      setCreating(false);
    }
  };

  const saveGameMemo = async (content: string) => {
    setGameSaving(true);
    setGameSaveError(null);
    setGameRetryContent(null);

    try {
      await createMemo(content);
    } catch (reason) {
      setGameSaveError(
        reason instanceof Error
          ? reason.message
          : "게임 결과를 주석에 저장하지 못했습니다.",
      );
      setGameRetryContent(content);
    } finally {
      setGameSaving(false);
    }
  };

  const commitGame = (content: string) => {
    setActiveGame(null);
    void saveGameMemo(content);
  };

  const toggleGame = (game: GameKey) => {
    setActiveGame((current) => (current === game ? null : game));
  };

  const closeGame = () => {
    setActiveGame(null);
  };

  const handleMessageInputChange = (value: string) => {
    setMessageInput(value);
    try {
      window.localStorage.setItem(messageStorageKey, value);
    } catch {
      // Local storage can be unavailable in private or restricted contexts.
    }
  };

  const handleMessageTitleChange = (value: string) => {
    setMessageTitle(value);
    try {
      window.localStorage.setItem(messageTitleStorageKey, value);
    } catch {
      // Local storage can be unavailable in private or restricted contexts.
    }
  };

  const handleDrawMessage = () => {
    if (gameSaving || creating || !canDrawMessage) return;

    const message = pickRandom(messageOptions);
    if (!message) return;

    commitGame(formatMessageMemo(message, messageTitle));
    handleMessageInputChange("");
    handleMessageTitleChange("");
  };

  const handleRollDice = () => {
    if (gameSaving || creating || !diceSpec) return;

    commitGame(formatDiceMemo(diceSpec, rollDice(diceSpec)));
  };

  const handleFlipCoin = () => {
    if (gameSaving || creating) return;

    commitGame(formatCoinMemo(flipCoin()));
  };

  const triggerActiveGame = () => {
    if (activeGame === "message") handleDrawMessage();
    else if (activeGame === "dice") handleRollDice();
  };

  const startEditing = (memo: Memo) => {
    setEditingId(memo.id);
    setEditContent(memo.content);
    setError(null);
  };

  const cancelEditing = () => {
    setEditingId(null);
    setEditContent("");
  };

  const handleUpdate = async (
    event: FormEvent<HTMLFormElement>,
    memoId: number,
  ) => {
    event.preventDefault();

    if (!editContent.trim() || savingId !== null) return;

    setSavingId(memoId);
    setError(null);

    try {
      const data = await apiFetch<Memo>(`/api/memos/${memoId}`, {
        method: "PUT",
        body: JSON.stringify({ content: editContent }),
      });
      setMemos((previous) =>
        sortMemos(
          previous.map((memo) => (memo.id === memoId ? data : memo)),
        ),
      );
      setEditingId(null);
      setEditContent("");
    } catch (reason) {
      setError(
        reason instanceof Error
          ? reason.message
          : "주석을 수정하지 못했습니다.",
      );
    } finally {
      setSavingId(null);
    }
  };

  const handleTogglePin = async (memo: Memo) => {
    if (pinningId !== null) return;
    if (
      memo.pinned &&
      !window.confirm(
        "고정을 해제하면 이 주석은 24시간 뒤 사라집니다. 정말 해제할까요?",
      )
    ) {
      return;
    }

    setPinningId(memo.id);
    setError(null);

    try {
      const data = await apiFetch<Memo>(`/api/memos/${memo.id}`, {
        method: "PUT",
        body: JSON.stringify({ pinned: !memo.pinned }),
      });
      setMemos((previous) =>
        sortMemos(
          previous.map((item) => (item.id === memo.id ? data : item)),
        ),
      );
    } catch (reason) {
      setError(
        reason instanceof Error
          ? reason.message
          : "주석 고정 상태를 변경하지 못했습니다.",
      );
    } finally {
      setPinningId(null);
    }
  };

  const handleToggleMemoCheck = async (
    memo: Memo,
    lineIndex: number,
  ) => {
    if (checkSavingRef.current !== null) return;

    const content = toggleNoteCheckLine(memo.content, lineIndex);
    if (content === null) return;

    const previous = memo.content;
    checkSavingRef.current = memo.id;
    setCheckSavingId(memo.id);
    setError(null);
    setMemos((items) =>
      sortMemos(
        items.map((item) => (item.id === memo.id ? { ...item, content } : item)),
      ),
    );

    try {
      const data = await apiFetch<Memo>(`/api/memos/${memo.id}`, {
        method: "PUT",
        body: JSON.stringify({ content }),
      });
      setMemos((items) =>
        sortMemos(items.map((item) => (item.id === memo.id ? data : item))),
      );
    } catch (reason) {
      setMemos((items) =>
        sortMemos(
          items.map((item) =>
            item.id === memo.id ? { ...item, content: previous } : item,
          ),
        ),
      );
      setError(
        reason instanceof Error
          ? reason.message
          : "주석을 수정하지 못했습니다.",
      );
    } finally {
      checkSavingRef.current = null;
      setCheckSavingId(null);
    }
  };

  const handleDelete = async (memo: Memo) => {
    if (
      deletingId !== null ||
      !window.confirm("이 주석을 삭제할까요?")
    ) {
      return;
    }

    setDeletingId(memo.id);
    setError(null);

    try {
      await apiFetch(`/api/memos/${memo.id}`, { method: "DELETE" });
      setMemos((previous) => previous.filter((item) => item.id !== memo.id));
      if (editingId === memo.id) {
        setEditingId(null);
        setEditContent("");
      }
    } catch (reason) {
      setError(
        reason instanceof Error
          ? reason.message
          : "주석을 삭제하지 못했습니다.",
      );
    } finally {
      setDeletingId(null);
    }
  };

  const renderMemoItem = (memo: Memo) => (
    <li className="memo-item" key={memo.id}>
      {editingId === memo.id ? (
        <form
          className="memo-edit-form"
          onSubmit={(event) => handleUpdate(event, memo.id)}
        >
          <textarea
            ref={editMemoRef}
            rows={1}
            value={editContent}
            maxLength={500}
            autoFocus
            autoComplete="off"
            aria-label="주석 수정"
            onKeyDown={handleMemoKeyDown}
            onChange={(event) => {
              setEditContent(event.target.value);
            }}
          />
          <div className="memo-item-actions">
            <button
              className="memo-text-button"
              type="button"
              onClick={cancelEditing}
            >
              취소
            </button>
            <button
              className="memo-text-button is-accent"
              type="submit"
              disabled={savingId !== null || !editContent.trim()}
            >
              {savingId === memo.id ? "저장 중..." : "저장"}
            </button>
          </div>
        </form>
      ) : (
        <div className={`memo-row${memo.pinned ? " is-pinned" : ""}`}>
          <MemoContent
            content={memo.content}
            disabled={checkSavingId !== null}
            onToggleCheck={(lineIndex) =>
              handleToggleMemoCheck(memo, lineIndex)
            }
          />
          <div className="memo-meta">
            <div className="memo-item-actions">
              <button
                className={`memo-text-button is-pin${
                  memo.pinned ? " is-active" : ""
                }`}
                type="button"
                aria-pressed={memo.pinned}
                disabled={pinningId !== null}
                title={
                  memo.pinned
                    ? "고정을 해제하면 24시간 뒤 사라집니다."
                    : "고정하면 계속 보관됩니다."
                }
                onClick={() => handleTogglePin(memo)}
              >
                {pinningId === memo.id
                  ? "변경 중..."
                  : memo.pinned
                    ? "고정 해제"
                    : "고정"}
              </button>
              <button
                className="memo-text-button"
                type="button"
                onClick={() => startEditing(memo)}
              >
                수정
              </button>
              <button
                className="memo-text-button is-danger"
                type="button"
                disabled={deletingId !== null}
                onClick={() => handleDelete(memo)}
              >
                {deletingId === memo.id ? "삭제 중..." : "삭제"}
              </button>
            </div>
            <span className="memo-item-time">
              {formatDateTime(memo.created_at)}
            </span>
          </div>
        </div>
      )}
    </li>
  );

  return (
    <div id="memo-page">
      <main>
        {loading ? (
          <p className="memo-status">불러오는 중...</p>
        ) : (
          <>
            {pinnedMemos.length > 0 ? (
              <section
                className="memo-pinned-section"
                aria-label="고정된 주석"
              >
                <ul className="memo-list">
                  {pinnedMemos.map(renderMemoItem)}
                </ul>
              </section>
            ) : null}
            <form className="memo-form" onSubmit={handleCreate}>
              <div className="memo-input-row">
                <textarea
                  id="memo-new-content"
                  ref={newMemoRef}
                  rows={1}
                  value={newContent}
                  maxLength={500}
                  placeholder="오늘의 한 줄을 남겨보세요."
                  autoComplete="off"
                  onKeyDown={handleMemoKeyDown}
                  onChange={(event) => {
                    setNewContent(event.target.value);
                  }}
                />
                <div className="memo-input-actions">
                  <button
                    className="memo-primary"
                    type="submit"
                    disabled={creating || gameSaving || !newContent.trim()}
                  >
                    {creating ? "추가 중" : "추가"}
                  </button>
                  <div
                    className="memo-game-bar"
                    role="group"
                    aria-label="미니게임"
                  >
                    {GAME_BUTTONS.map(({ key, label, title, instant }) => (
                      <button
                        key={key}
                        type="button"
                        className={`memo-game-button${
                          activeGame === key ? " is-active" : ""
                        }`}
                        aria-label={title}
                        title={title}
                        aria-expanded={
                          instant ? undefined : activeGame === key
                        }
                        aria-controls={
                          instant ? undefined : `memo-game-panel-${key}`
                        }
                        disabled={creating || gameSaving}
                        onClick={() => {
                          if (instant) handleFlipCoin();
                          else toggleGame(key);
                        }}
                      >
                        {label}
                      </button>
                    ))}
                  </div>
                </div>
              </div>
            </form>
            {activeGame ? (
              <section
                className="memo-game-panel"
                id={`memo-game-panel-${activeGame}`}
                aria-label={activeGameMeta?.title}
                onKeyDown={(event) => {
                  if (event.key === "Escape") {
                    event.stopPropagation();
                    closeGame();
                    return;
                  }

                  if (
                    event.key === "Enter" &&
                    (event.ctrlKey || event.metaKey)
                  ) {
                    event.preventDefault();
                    event.stopPropagation();
                    triggerActiveGame();
                  }
                }}
              >
                <div className="memo-game-panel-head">
                  <h2 className="memo-game-title">
                    {activeGameMeta?.title}
                  </h2>
                  <button
                    type="button"
                    className="memo-text-button"
                    onClick={closeGame}
                  >
                    닫기
                  </button>
                </div>

                {activeGame === "message" ? (
                  <>
                    <div className="memo-game-message-layout">
                      <div className="memo-game-message-fields">
                        <input
                          id="memo-game-title"
                          ref={gameTitleRef}
                          className="memo-game-input"
                          type="text"
                          value={messageTitle}
                          maxLength={MEMO_GAME_TITLE_MAX_LENGTH}
                          autoComplete="off"
                          aria-label="제목 (선택)"
                          placeholder="제목 (선택) · 예: 오늘의 점심 메뉴"
                          onChange={(event) =>
                            handleMessageTitleChange(event.target.value)
                          }
                          onKeyDown={(event) => {
                            if (
                              event.key === "Enter" &&
                              !event.ctrlKey &&
                              !event.metaKey
                            ) {
                              event.preventDefault();
                              gameMessageRef.current?.focus();
                            }
                          }}
                        />
                        <textarea
                          id="memo-game-messages"
                          ref={gameMessageRef}
                          className="memo-game-textarea"
                          rows={2}
                          value={messageInput}
                          maxLength={MEMO_GAME_MESSAGE_MAX_LENGTH}
                          aria-label="메시지 목록"
                          placeholder="메시지를 띄어쓰기, 쉼표, /, 줄바꿈으로 구분해주세요."
                          onChange={(event) =>
                            handleMessageInputChange(event.target.value)
                          }
                        />
                      </div>
                      <button
                        type="button"
                        className="memo-game-action memo-game-draw-action"
                        onClick={handleDrawMessage}
                        disabled={gameSaving || creating || !canDrawMessage}
                      >
                        뽑기
                      </button>
                    </div>
                    <p
                      className={`memo-game-hint${
                        messageTooMany || messageTooLong ? " is-error" : ""
                      }`}
                    >
                      {messageCount === 0
                        ? "메시지를 입력해주세요."
                        : messageCount === 1
                          ? "메시지를 2개 이상 입력해주세요."
                          : messageTooMany
                            ? `메시지는 최대 ${MEMO_GAME_MESSAGE_MAX_ITEMS}개까지 사용할 수 있습니다.`
                            : messageTooLong
                              ? `각 메시지는 ${MEMO_GAME_MESSAGE_ITEM_MAX_LENGTH}자 이하로 입력해주세요.`
                              : `${messageCount}개 중 하나를 뽑습니다.`}
                    </p>
                  </>
                ) : null}

                {activeGame === "dice" ? (
                  <>
                    <label
                      className="memo-game-label"
                      htmlFor="memo-game-dice"
                    >
                      주사위 표기
                    </label>
                    <div className="memo-game-dice-row">
                      <input
                        id="memo-game-dice"
                        ref={gameDiceRef}
                        className="memo-game-input"
                        type="text"
                        value={diceInput}
                        maxLength={12}
                        autoComplete="off"
                        placeholder="2d6"
                        onChange={(event) =>
                          setDiceInput(event.target.value)
                        }
                        onKeyDown={(event) => {
                          if (
                            event.key === "Enter" &&
                            !event.ctrlKey &&
                            !event.metaKey
                          ) {
                            event.preventDefault();
                            handleRollDice();
                          }
                        }}
                      />
                      <button
                        type="button"
                        className="memo-game-action"
                        onClick={handleRollDice}
                        disabled={gameSaving || creating || !diceSpec}
                      >
                        굴리기
                      </button>
                    </div>
                    <p
                      className={`memo-game-hint${
                        diceInvalid ? " is-error" : ""
                      }`}
                    >
                      {diceInvalid
                        ? `1~${MEMO_GAME_DICE_MAX_COUNT}개, 2~${MEMO_GAME_DICE_MAX_SIDES}면체로 입력해주세요. 예: 2d6`
                        : `1~${MEMO_GAME_DICE_MAX_COUNT}개, 2~${MEMO_GAME_DICE_MAX_SIDES}면체. 예: 2d6`}
                    </p>
                  </>
                ) : null}

              </section>
            ) : null}
            {gameSaveError ? (
              <p className="memo-error">
                {gameSaveError}
                {gameRetryContent ? (
                  <>
                    {" "}
                    <button
                      type="button"
                      className="memo-text-button is-accent"
                      onClick={() => saveGameMemo(gameRetryContent)}
                      disabled={gameSaving}
                    >
                      다시 저장
                    </button>
                  </>
                ) : null}
              </p>
            ) : null}
            {error ? <p className="memo-error">{error}</p> : null}
            {memos.length === 0 ? (
              <>
                <div className="memo-divider" aria-hidden="true" />
                <section className="memo-list-section">
                  <p className="memo-status">
                    {username} 계정의 기록이 없습니다.
                  </p>
                </section>
              </>
            ) : unpinnedMemos.length > 0 ? (
              <>
                <div className="memo-divider" aria-hidden="true" />
                <section className="memo-list-section">
                  <ul className="memo-list">
                    {visibleMemos.map(renderMemoItem)}
                  </ul>
                </section>
                <Pagination
                  page={currentPage}
                  totalPages={totalPages}
                  onChange={setPage}
                />
              </>
            ) : null}
          </>
        )}
      </main>
    </div>
  );
}
