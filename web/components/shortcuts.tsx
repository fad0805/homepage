"use client";
import { useEffect } from "react";
import { useRouter, usePathname } from "next/navigation";

import { isAuthenticated } from "@/components/authentication"

function isEditableElement(element: Element | null) {
    if (!element) return false;

    return (
        element.tagName === 'INPUT' ||
        element.tagName === 'TEXTAREA' ||
        element.tagName === 'SELECT' ||
        (element as HTMLElement).isContentEditable
    );
}

function isVisible(element: HTMLElement) {
    return (
        element.getClientRects().length > 0 &&
        !element.closest('[aria-hidden="true"]')
    );
}

function isEnabledSubmitButton(element: HTMLElement) {
    if (!isVisible(element)) return false;
    if (
        element instanceof HTMLButtonElement ||
        element instanceof HTMLInputElement
    ) {
        return !element.disabled;
    }
    return false;
}

function submitOpenDialog() {
    const dialogs = Array.from(
        document.querySelectorAll<HTMLElement>('[role="dialog"]'),
    );

    for (let index = dialogs.length - 1; index >= 0; index -= 1) {
        const dialog = dialogs[index];
        if (!isVisible(dialog)) continue;

        const dialogSubmitters = Array.from(
            dialog.querySelectorAll<HTMLElement>(
                'button[type="submit"], input[type="submit"]',
            ),
        );

        if (dialogSubmitters.length > 0) {
            const dialogSubmitter = dialogSubmitters
                .reverse()
                .find(isEnabledSubmitButton);
            if (!dialogSubmitter) return false;

            dialogSubmitter.click();
            return true;
        }

        const form = dialog.querySelector<HTMLFormElement>('form');
        if (!form) {
            // Some dialogs handle saving through a primary button click
            // instead of a form submit.
            const primaryButton = Array.from(
                dialog.querySelectorAll<HTMLElement>('button'),
            )
                .reverse()
                .find(
                    (button) =>
                        isEnabledSubmitButton(button) &&
                        (button.classList.contains('primary') ||
                            button.classList.contains('planner-primary') ||
                            button.classList.contains('bookmark-primary')),
                );

            if (primaryButton) {
                primaryButton.click();
                return true;
            }
            continue;
        }

        const formSubmitters = Array.from(
            form.querySelectorAll<HTMLElement>(
                'button:not([type]), button[type="submit"], input[type="submit"]',
            ),
        );

        if (formSubmitters.length > 0) {
            const formSubmitter = formSubmitters
                .reverse()
                .find(isEnabledSubmitButton);
            if (!formSubmitter) return false;

            formSubmitter.click();
        } else {
            form.requestSubmit();
        }
        return true;
    }

    return false;
}

export const Shortcuts = ({
children,
}:{
children: React.ReactNode;
}) => {
    const pathname = usePathname();
    const router = useRouter();
    
    useEffect(() => {
        const handleKeyDown = (event: KeyboardEvent) => {
            if (event.defaultPrevented || event.isComposing) return;

            // Ctrl/Cmd+Enter submits the open modal's form, so edit and
            // create dialogs can be saved without reaching for the mouse.
            if (
                (event.ctrlKey || event.metaKey) &&
                !event.altKey &&
                !event.shiftKey &&
                !event.repeat &&
                (event.key === 'Enter' ||
                    event.code === 'Enter' ||
                    event.code === 'NumpadEnter')
            ) {
                if (submitOpenDialog()) {
                    event.preventDefault();
                }
                return;
            }

            if (event.ctrlKey || event.metaKey || event.altKey) return;

            if (isEditableElement(document.activeElement)) return;

            // Check the physical key as well so the shortcut keeps working
            // while a Korean (or other non-Latin) input mode is active.
            if (
                event.code === 'KeyQ' ||
                event.key === 'q' ||
                event.key === 'Q'
            ) {
                if (pathname === '/signin') return;

                if (pathname.startsWith('/admin')) {
                    if (pathname !== '/admin') router.push('/admin');
                    return;
                }

                isAuthenticated(router).then(isAuth => {
                    if(isAuth) router.push('/admin');
                    else router.push('/signin');
                });
            }
        };

        window.addEventListener('keydown', handleKeyDown);

        return () => {
            window.removeEventListener('keydown', handleKeyDown);
        };
    }, [pathname, router]);

    return <>{children}</>;
};
