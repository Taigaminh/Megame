import os
import random
import pygame

from thuvien import Screen, Frame, Label, Button, Scrolling

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

def load_vn_font(size, bold=False):
    """Ưu tiên font có dấu tiếng Việt trên Windows/Linux/Android, có fallback an toàn."""
    candidates = [
        os.path.join(BASE_DIR, "assets", "font.ttf"),
        r"C:\Windows\Fonts\segoeui.ttf",
        r"C:\Windows\Fonts\arial.ttf",
        r"C:\Windows\Fonts\tahoma.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/system/fonts/Roboto-Regular.ttf",
    ]
    for path in candidates:
        if os.path.exists(path):
            try:
                font = pygame.font.Font(path, size)
                font.set_bold(bold)
                return font
            except Exception:
                pass

    for name in ("segoeui", "arial", "tahoma", "dejavusans", "roboto"):
        matched = pygame.font.match_font(name, bold=bold)
        if matched:
            try:
                return pygame.font.Font(matched, size)
            except Exception:
                pass
    return pygame.font.SysFont(None, size, bold=bold)


def load_jpg(rel_path, size, fallback_color=(30, 41, 59)):
    full_path = os.path.join(BASE_DIR, rel_path)
    if os.path.exists(full_path):
        try:
            img = pygame.image.load(full_path).convert()
            return pygame.transform.smoothscale(img, size)
        except Exception as exc:
            print(f"[JPG ERROR] {full_path}: {exc}")
    else:
        print(f"[JPG MISSING] {full_path}")
    surf = pygame.Surface(size, pygame.SRCALPHA)
    surf.fill((*fallback_color[:3], 255))
    return surf


def dispatch_widget_event(widget, event):
    """Đẩy event xuống đúng widget/Screen con (vì Screen chỉ có handle_events)."""
    if not getattr(widget, "effective_visible", getattr(widget, "visible", True)):
        return False

    if isinstance(widget, Screen):
        for child in reversed(widget.widgets):
            if dispatch_widget_event(child, event):
                return True
        return False

    if isinstance(widget, Scrolling):
        if widget.handle_event(event):
            return True
        for w in reversed(widget.widgets):
            if dispatch_widget_event(w, event):
                return True
        return False

    if isinstance(widget, Frame):
        for w in reversed(widget.widgets):
            if dispatch_widget_event(w, event):
                return True
        return False

    if hasattr(widget, "handle_event"):
        return bool(widget.handle_event(event))
    return False

danban=1

def main():
    pygame.init()
    W, H = 960, 540
    CX, CY = W // 2, H // 2

    f_title = load_vn_font(50, bold=True)
    f_h2 = load_vn_font(28, bold=True)
    f_btn = load_vn_font(20, bold=True)
    f_small = load_vn_font(17, bold=False)

    root = Screen(
        title="Điệp Viên 11A2 - v1.1 (Tiếng Việt)",
        size=(W, H, 1.0, 1.0),
        location=(CX, CY, 1.0, 1.0),
        fps=60,
        clear_color=(15, 23, 42),
        own_window=True,
    )

    state = {
        "screen": "menu",
        "next_screen": "map",
        "loading_left": 0.0,
        "selected_char": None,
        "selected_map": None,
        "dialogue_idx": 0,
        "flash_left": 0.0,
    }
    dialogues = [
        "hôm nay chúng ta sẽ chơi\ncò quay nga",
        "ok cái đcm m",
    ]

    # 1. Menu chính
    sc_menu = Screen(
        parent=root, size=(W, H, 1.0, 1.0), location=(CX, CY, 1.0, 1.0),
        bg_image=load_jpg("assets/menu_bg.jpg", (W, H), (55, 75, 95)),
        bg_image_fit="cover", own_window=False, visible=True,
    )
    sc_menu.add_widget(Label("ĐIỆP VIÊN 11A2", f_title, parent=sc_menu, location=(CX, 82, 1.0, 1.0), text_color=(244, 114, 182)))
    sc_menu.add_widget(Label("v1.1\n(Tiếng Việt)", f_small, parent=sc_menu, location=(W - 95, 175, 1.0, 1.0)))

    menu_panel = Frame(
        parent=sc_menu, size=(280, 220, 1.0, 1.0), location=(CX, 355, 1.0, 1.0),
        bg_color=(30, 41, 59, 185), border_radius=12, clip_children=False,
    )
    sc_menu.add_widget(menu_panel)
    mpx, mpy = menu_panel.rect.center

    # 2. Chọn nhân vật
    sc_chars = Screen(
        parent=root, size=(W, H, 1.0, 1.0), location=(CX, CY, 1.0, 1.0),
        bg_image=load_jpg("assets/char_bg.jpg", (W, H), (45, 55, 72)),
        bg_image_fit="cover", own_window=False, visible=False,
    )
    sc_chars.add_widget(Label("CHỌN NHÂN VẬT", f_h2, parent=sc_chars, location=(CX, 55, 1.0, 1.0)))
    lbl_picked = Label("Chưa chọn", f_small, parent=sc_chars, location=(W - 110, 55, 1.0, 1.0), bg_color=(15, 23, 42, 200), border_radius=8)
    sc_chars.add_widget(lbl_picked)

    char_scroll = Scrolling(
        parent=sc_chars, size=(920, 290, 1.0, 1.0), location=(CX, CY + 15, 1.0, 1.0),
        columns=5, item_size=(170, 240), gap_x=12, gap_y=12,
        scroll_axis="horizontal", bg_color=(6, 182, 212, 175), border_radius=10,
    )
    sc_chars.add_widget(char_scroll)

    roster = [
        ("Vua Quốc Vương", "assets/char_1.jpg", (30, 41, 59)),
        ("Đinh Ngọc Khánh", "assets/char_2.jpg", (59, 130, 246)),
        ("Đinh Hữu Tài", "assets/char_3.jpg", (16, 185, 129)),
        ("Mèo Ba Rọi", "assets/char_4.jpg", (245, 158, 11)),
        ("???", "assets/char_5.jpg", (15, 23, 42)),
    ]

    # 3. Đang tải
    sc_load = Screen(
        parent=root, size=(W, H, 1.0, 1.0), location=(CX, CY, 1.0, 1.0),
        bg_image=load_jpg("assets/loading_bg.jpg", (W, H), (30, 35, 45)),
        bg_image_fit="cover", own_window=False, visible=False,
    )
    sc_load.add_widget(Label("Đang Tải...", f_h2, parent=sc_load, location=(145, 110, 1.0, 1.0), bg_color=(15, 23, 42, 160), border_radius=8))

    # 4. Bản đồ
    sc_map = Screen(
        parent=root, size=(W, H, 1.0, 1.0), location=(CX, CY, 1.0, 1.0),
        bg_image=load_jpg("assets/map_bg.jpg", (W, H), (82, 92, 74)),
        bg_image_fit="cover", own_window=False, visible=False,
    )

    # 5. Cò quay Nga
    sc_roulette = Screen(
        parent=root, size=(W, H, 1.0, 1.0), location=(CX, CY, 1.0, 1.0),
        bg_image=load_jpg("assets/dealer_bg.jpg", (W, H), (60, 46, 38)),
        bg_image_fit="cover", own_window=False, visible=False,
    )
    lbl_bubble = Label(
        dialogues[0], f_small, parent=sc_roulette, location=(CX + 190, 115, 1.0, 1.0),
        bg_color=(248, 250, 252, 245), text_color=(15, 23, 42), border_radius=16, padding_x=18, padding_y=12,
    )
    sc_roulette.add_widget(lbl_bubble)

    bottom_bar = Frame(
        parent=sc_roulette, size=(W, 205, 1.0, 1.0), location=(CX, H - 102, 1.0, 1.0),
        bg_color=(115, 115, 115, 245), border_radius=0, clip_children=False,
    )
    sc_roulette.add_widget(bottom_bar)
    bbx, bby = bottom_bar.rect.center

    lbl_gun = Label(
        "", f_small, parent=bottom_bar, size=(120, 120, 1.0, 1.0),
        location=(bbx + 30, bby + 25, 1.0, 1.0),
        bg_image=load_jpg("assets/gun.jpg", (120, 120), (180, 110, 40)), visible=False,
    )
    bottom_bar.add_widget(lbl_gun)

    lbl_result = Label("", f_title, parent=sc_roulette, location=(CX, CY - 20, 1.0, 1.0), text_color=(254, 240, 138), visible=False)
    sc_roulette.add_widget(lbl_result)

    def next_dialogue():
        global danban
        lbl_gun.set_visible(True)
        lbl_result.set_visible(True)
        lbl_bubble.set_visible(True)
        if danban==1:
            lbl_bubble.set_text("ok cái đcm m")
            lbl_result.set_text("Mày đã thắng")
            return
        else:danban-=1
        if danban==1:
            lbl_bubble.set_text("ezzzz dễ vn")
            lbl_result.set_text("Mày đã ngu")
        danban=(6+danban)%6
        lbl_gun.set_visible(False)
    def spin_roulette():
        global danban
        lbl_gun.set_visible(True)
        lbl_bubble.set_visible(True)
        danban=random.randint(1,6)
        lbl_bubble.set_text("dủ trình không")
        lbl_gun.set_visible(False)

    bt_re=Button("QUAY CÒ", f_small, parent=bottom_bar, size=(130, 38, 1.0, 1.0), location=(bbx - 230, bby - 62, 1.0, 1.0),on_click=lambda: spin_roulette())
    bt_fire=Button("BẮN", f_btn, parent=bottom_bar, size=(150, 42, 1.0, 1.0), location=(bbx, bby - 62, 1.0, 1.0),on_click=lambda: next_dialogue())
    bottom_bar.add_widget(bt_re)
    bottom_bar.add_widget(bt_fire)

    # Modal cài đặt
    modal_settings = Frame(
        parent=root, size=(420, 220, 1.0, 1.0), location=(CX, CY, 1.0, 1.0),
        visible=False, blur_strength=7, blur_tint=(15, 23, 42, 185),
        border_color=(250, 204, 21), border_width=2, border_radius=14, clip_children=False,
    )
    msx, msy = modal_settings.rect.center
    modal_settings.add_widget(Label("CÀI ĐẶT", f_h2, parent=modal_settings, location=(msx, msy - 60, 1.0, 1.0)))
    modal_settings.add_widget(Label("Âm thanh: BẬT | Tiếng Việt", f_small, parent=modal_settings, location=(msx, msy - 5, 1.0, 1.0)))

    screens = {
        "menu": sc_menu,
        "chars": sc_chars,
        "loading": sc_load,
        "map": sc_map,
        "roulette": sc_roulette,
    }
    root.widgets = [sc_menu, sc_chars, sc_load, sc_map, sc_roulette, modal_settings]

    def sync_screens():
        for name, sc in screens.items():
            sc.set_visible(name == state["screen"], sync_children=True)

    def start_loading(target, sec=1.1):
        state["next_screen"] = target
        state["loading_left"] = sec
        state["screen"] = "loading"
        sync_screens()

    def pick_char(name):
        state["selected_char"] = name
        lbl_picked.set_text(name)
        btn_go.set_enabled(True)

    def enter_map(map_name):
        state["selected_map"] = map_name
        state["dialogue_idx"] = 0
        state["flash_left"] = 0.0
        bottom_bar.set_visible(True)
        lbl_bubble.set_text(dialogues[0])
        lbl_gun.set_visible(False)
        lbl_result.set_visible(False)
        start_loading("roulette", 1.0)

    
    # Nút Menu
    menu_panel.add_widget(Button("BẮT ĐẦU", f_btn, parent=menu_panel, size=(230, 52, 1.0, 1.0), location=(mpx, mpy - 62, 1.0, 1.0), on_click=lambda: (state.update({"screen": "chars"}), sync_screens())))
    menu_panel.add_widget(Button("CÀI ĐẶT", f_btn, parent=menu_panel, size=(230, 52, 1.0, 1.0), location=(mpx, mpy, 1.0, 1.0), on_click=lambda: modal_settings.set_visible(True)))
    menu_panel.add_widget(Button("THOÁT", f_btn, parent=menu_panel, size=(230, 52, 1.0, 1.0), location=(mpx, mpy + 62, 1.0, 1.0), on_click=lambda: setattr(root, "running", False)))

    # Nút Chọn nhân vật
    sc_chars.add_widget(Button("VỀ", f_btn, parent=sc_chars, size=(95, 42, 1.0, 1.0), location=(70, 55, 1.0, 1.0), on_click=lambda: (state.update({"screen": "menu"}), sync_screens())))
    btn_go = Button("ĐI", f_btn, parent=sc_chars, size=(95, 42, 1.0, 1.0), location=(W - 225, 55, 1.0, 1.0), enabled=False, on_click=lambda: start_loading("map", 1.1))
    sc_chars.add_widget(btn_go)

    for name, path, col in roster:
        card = Frame(size=(170, 240, 1.0, 1.0), bg_color=(15, 23, 42, 225), border_radius=8, padding_x=6, padding_y=6, clip_children=False)
        ccx, ccy = card.rect.center
        card.add_widget(Label("", f_small, parent=card, size=(150, 145, 1.0, 1.0), location=(ccx, ccy - 30, 1.0, 1.0), bg_image=load_jpg(path, (150, 145), col)))
        card.add_widget(Label(name, f_small, parent=card, location=(ccx, ccy + 62, 1.0, 1.0)))
        card.add_widget(Button("Chọn", f_small, parent=card, size=(110, 32, 1.0, 1.0), location=(ccx, ccy + 96, 1.0, 1.0), on_click=lambda n=name: pick_char(n)))
        char_scroll.add_group(card)

    # Nút Bản đồ
    sc_map.add_widget(Button("VỀ", f_small, parent=sc_map, size=(85, 36, 1.0, 1.0), location=(65, 38, 1.0, 1.0), on_click=lambda: (state.update({"screen": "chars"}), sync_screens())))
    sc_map.add_widget(Button("VUA SÓC LỌ", f_btn, parent=sc_map, size=(170, 46, 1.0, 1.0), location=(210, 345, 1.0, 1.0), on_click=lambda: enter_map("VUA SÓC LỌ")))
    sc_map.add_widget(Button("CÒ QUAY KHÁNH", f_btn, parent=sc_map, size=(200, 46, 1.0, 1.0), location=(635, 145, 1.0, 1.0), on_click=lambda: enter_map("CÒ QUAY KHÁNH")))

    # Nút Cò quay Nga
    bottom_bar.add_widget(Button("BẢN ĐỒ", f_small, parent=bottom_bar, size=(130, 38, 1.0, 1.0), location=(bbx + 230, bby - 62, 1.0, 1.0), on_click=lambda: (state.update({"screen": "map"}), sync_screens())))

    # Nút đóng modal
    modal_settings.add_widget(Button("ĐÓNG", f_btn, parent=modal_settings, size=(130, 40, 1.0, 1.0), location=(msx, msy + 62, 1.0, 1.0), on_click=lambda: modal_settings.set_visible(False)))

    sync_screens()
    root.running = True

    while root.running:
        dt = min(root.clock.tick(root.fps) / 1000.0, 0.05)

        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                root.running = False
                break
            if modal_settings.visible:
                dispatch_widget_event(modal_settings, event)
            else:
                active = screens[state["screen"]]
                dispatch_widget_event(active, event)

        if not root.running:
            break

        if state["screen"] == "loading":
            state["loading_left"] -= dt
            if state["loading_left"] <= 0:
                state["screen"] = state["next_screen"]
                sync_screens()

        root.update(dt)
        root.draw()

        if state["flash_left"] > 0:
            state["flash_left"] = max(0.0, state["flash_left"] - dt)
            red = pygame.Surface((W, H), pygame.SRCALPHA)
            red.fill((220, 38, 38, int(150 * min(1.0, state["flash_left"]))))
            root.surface.blit(red, (0, 0))
            pygame.display.flip()

    pygame.quit()


if __name__ == "__main__":
    main()
