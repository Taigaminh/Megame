
import inspect
import pygame
import math

def _clamp01(value):
    return max(0.0, min(1.0, float(value)))


def normalize_spec4(spec, fallback_xy=(180, 54)):
    """Chuẩn hóa về bộ 4: (a, b, r_a, r_b) với r_a, r_b trong [0, 1]."""
    if spec is None:
        return (None, None, 1.0, 1.0)
    items = list(spec)
    if len(items) < 2:
        raise ValueError("Spec phải có ít nhất 2 phần tử (a, b).")
    a = items[0] if items[0] is not None else fallback_xy[0]
    b = items[1] if items[1] is not None else fallback_xy[1]
    ra = _clamp01(items[2]) if len(items) >= 3 and items[2] is not None else 1.0
    rb = _clamp01(items[3]) if len(items) >= 4 and items[3] is not None else 1.0
    return (a, b, ra, rb)


def _apply_rounded_mask(surface, radius):
    w, h = surface.get_size()
    if radius <= 0 or w <= 0 or h <= 0:
        return surface
    radius = min(radius, min(w, h) // 2)
    mask = pygame.Surface((w, h), pygame.SRCALPHA)
    pygame.draw.rect(mask, (255, 255, 255, 255), (0, 0, w, h), border_radius=radius)
    rounded = pygame.Surface((w, h), pygame.SRCALPHA)
    rounded.blit(surface, (0, 0))
    rounded.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MIN)
    return rounded


def _build_blurred_backdrop(screen, rect, radius, blur_strength=6, tint_color=(15, 23, 42, 130)):
    """Chụp phần nền đã vẽ phía sau rect, làm mờ 2-pass, phủ kính mờ và bo góc."""
    screen_rect = screen.get_rect()
    clip_rect = rect.clip(screen_rect)
    if clip_rect.width <= 1 or clip_rect.height <= 1:
        return None

    snap = screen.subsurface(clip_rect).copy()

    strength = max(1, int(blur_strength))
    small_w = max(1, clip_rect.width // strength)
    small_h = max(1, clip_rect.height // strength)
    tiny = pygame.transform.smoothscale(snap, (small_w, small_h))
    blurred = pygame.transform.smoothscale(tiny, (clip_rect.width, clip_rect.height)).convert_alpha()

    canvas = pygame.Surface(rect.size, pygame.SRCALPHA)
    canvas.blit(blurred, (clip_rect.x - rect.x, clip_rect.y - rect.y))

    if tint_color is not None:
        tint = pygame.Surface(rect.size, pygame.SRCALPHA)
        if len(tint_color) == 4:
            tint.fill(tint_color)
        else:
            tint.fill((*tint_color[:3], 130))
        canvas.blit(tint, (0, 0))

    return _apply_rounded_mask(canvas, radius)


class _WidgetMixin:
    """Cây cha-con (chỉ kế thừa size, location, visible), center riêng và describe()."""

    def _init_tree_state(self, parent, size, location, visible, default_rect_size=(180, 54)):
        self.parent = None
        self.children = []
        self.size_spec = (None, None, 1.0, 1.0)
        self.location_spec = (None, None, 1.0, 1.0)
        self.visible = bool(visible)
        self.rect = pygame.Rect(0, 0, default_rect_size[0], default_rect_size[1])
        self._bg_cache = {}
        self._blur_cache = None
        self._blur_frame_counter = 0

        self.set_parent(parent, sync=False)
        if getattr(self, "fixed_size", True):
            self.set_size(size, sync_children=False)
        self.set_location(location, sync_children=False)
        self.sync_from_parent(recursive=True)

    @property
    def center(self):
        """Tâm riêng của widget, không kế thừa và không truyền xuống con."""
        return self.rect.center

    @center.setter
    def center(self, value):
        self.rect.center = (int(round(value[0])), int(round(value[1])))

    @property
    def effective_visible(self):
        if not self.visible:
            return False
        if self.parent is not None:
            return getattr(self.parent, "effective_visible", getattr(self.parent, "visible", True))
        return True

    def set_parent(self, parent, sync=True):
        if self.parent is parent:
            return
        if self.parent is not None and hasattr(self.parent, "children") and self in self.parent.children:
            self.parent.children.remove(self)
        self.parent = parent
        if parent is not None and hasattr(parent, "children") and self not in parent.children:
            parent.children.append(self)
        if sync:
            self.sync_from_parent(recursive=True)

    def _resolve_size(self):
        parent_rect = getattr(self.parent, "rect", None)
        parent_w = parent_rect.width if parent_rect else 180
        parent_h = parent_rect.height if parent_rect else 54
        w, h, rw, rh = normalize_spec4(self.size_spec, fallback_xy=(parent_w, parent_h))
        return (
            max(1, int(round(float(w) * rw))),
            max(1, int(round(float(h) * rh))),
        )

    def _resolve_location(self):
        parent_rect = getattr(self.parent, "rect", None)
        parent_x = parent_rect.centerx if parent_rect else 0
        parent_y = parent_rect.centery if parent_rect else 0
        x, y, rx, ry = normalize_spec4(self.location_spec, fallback_xy=(parent_x, parent_y))
        if parent_rect is not None:
            cx = parent_x + (float(x) - parent_x) * rx
            cy = parent_y + (float(y) - parent_y) * ry
        else:
            cx = float(x) * rx
            cy = float(y) * ry
        return (int(round(cx)), int(round(cy)))

    def sync_from_parent(self, recursive=True):
        """Chỉ đồng bộ size, location và visible từ cha xuống con; không truyền center."""
        old_size = self.rect.size
        self.rect.size = self._resolve_size() if getattr(self, "fixed_size", True) else self._compute_auto_size()
        self.rect.center = self._resolve_location()
        if self.rect.size != old_size:
            self._bg_cache.clear()
            self._blur_cache = None
        if recursive:
            for child in self.children:
                if hasattr(child, "sync_from_parent"):
                    child.sync_from_parent(recursive=True)

    def set_size(self, size, sync_children=True):
        if hasattr(self, "fixed_size") and size is None:
            self.fixed_size = False
            self.size_spec = (None, None, 1.0, 1.0)
        else:
            parent_rect = getattr(self.parent, "rect", None)
            parent_w = parent_rect.width if parent_rect else 180
            parent_h = parent_rect.height if parent_rect else 54
            if hasattr(self, "fixed_size"):
                self.fixed_size = True
            self.size_spec = normalize_spec4(size, fallback_xy=(parent_w, parent_h))
        self.sync_from_parent(recursive=sync_children)

    def set_location(self, location, sync_children=True):
        parent_rect = getattr(self.parent, "rect", None)
        parent_x = parent_rect.centerx if parent_rect else 0
        parent_y = parent_rect.centery if parent_rect else 0
        self.location_spec = normalize_spec4(location, fallback_xy=(parent_x, parent_y))
        self.sync_from_parent(recursive=sync_children)

    def set_visible(self, visible, sync_children=True):
        self.visible = bool(visible)
        if not self.effective_visible and hasattr(self, "reset_interaction"):
            self.reset_interaction()
        if sync_children:
            for child in self.children:
                if hasattr(child, "sync_from_parent"):
                    child.sync_from_parent(recursive=True)

    def _fit_bg_surface(self, src, target_w, target_h):
        sw, sh = src.get_size()
        if sw <= 0 or sh <= 0:
            return None
        if self.bg_image_fit == "cover":
            scale = max(target_w / sw, target_h / sh)
            nw, nh = max(1, int(round(sw * scale))), max(1, int(round(sh * scale)))
            scaled = pygame.transform.smoothscale(src, (nw, nh))
            crop_rect = pygame.Rect((nw - target_w) // 2, (nh - target_h) // 2, target_w, target_h)
            fitted = pygame.Surface((target_w, target_h), pygame.SRCALPHA)
            fitted.blit(scaled, (0, 0), crop_rect)
        else:
            fitted = pygame.transform.smoothscale(src, (target_w, target_h))
        return fitted.convert_alpha()

    def _build_rounded_bg(self, src, width, height, radius, cache_key, dim_alpha=None):
        cached = self._bg_cache.get(cache_key)
        if cached is not None:
            return cached
        fitted = self._fit_bg_surface(src, width, height)
        if fitted is None:
            return None
        if radius > 0:
            fitted = _apply_rounded_mask(fitted, radius)
        if dim_alpha is not None:
            fitted = fitted.copy()
            alpha_layer = pygame.Surface((width, height), pygame.SRCALPHA)
            alpha_layer.fill((255, 255, 255, dim_alpha))
            fitted.blit(alpha_layer, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
        self._bg_cache[cache_key] = fitted
        return fitted

    def _draw_backdrop(self, screen, draw_rect, radius, bg_src=None, fill_color=None, dim_alpha=None):
        blur_strength = getattr(self, "blur_strength", 0)
        if blur_strength > 0:
            interval = max(1, int(getattr(self, "blur_interval", 1)))
            if self._blur_cache is None or self._blur_frame_counter % interval == 0:
                self._blur_cache = _build_blurred_backdrop(
                    screen,
                    draw_rect,
                    radius=radius,
                    blur_strength=blur_strength,
                    tint_color=getattr(self, "blur_tint", (15, 23, 42, 130)),
                )
            self._blur_frame_counter += 1
            if self._blur_cache is not None:
                screen.blit(self._blur_cache, draw_rect.topleft)
                return

        if bg_src is not None:
            key = ("bg", id(bg_src), draw_rect.width, draw_rect.height, radius, self.bg_image_fit, dim_alpha)
            bg_surf = self._build_rounded_bg(bg_src, draw_rect.width, draw_rect.height, radius, key, dim_alpha=dim_alpha)
            if bg_surf is not None:
                screen.blit(bg_surf, draw_rect.topleft)
                return

        if fill_color is not None:
            if len(fill_color) == 4:
                overlay = pygame.Surface(draw_rect.size, pygame.SRCALPHA)
                pygame.draw.rect(overlay, fill_color, (0, 0, draw_rect.width, draw_rect.height), border_radius=radius)
                screen.blit(overlay, draw_rect.topleft)
            else:
                pygame.draw.rect(screen, fill_color, draw_rect, border_radius=radius)

    @classmethod
    def describe_params(cls, instance=None, as_text=False):
        sig = inspect.signature(cls.__init__)
        lines = [f"=== THAM SỐ CỦA {cls.__name__.upper()} ==="]
        for name, param in sig.parameters.items():
            if name == "self":
                continue
            default = "<bắt buộc>" if param.default is inspect.Parameter.empty else repr(param.default)
            desc = cls.PARAM_DESCRIPTIONS.get(name, "Không có mô tả.")
            if instance is not None:
                if name == "size":
                    current = (
                        f"{instance.size_spec} -> rect={instance.rect.size}"
                        if getattr(instance, "fixed_size", True)
                        else f"None (auto) -> rect={instance.rect.size}"
                    )
                elif name == "location":
                    current = f"{instance.location_spec} -> center={instance.center}"
                elif name == "icon":
                    val = instance._icon_raw
                    current = f"<Surface {val.get_size()}>" if val is not None else "None"
                elif name == "bg_image":
                    val = instance.bg_images.get("normal") if hasattr(instance, "bg_images") else instance.bg_image
                    current = f"<Surface {val.get_size()}>" if val is not None else "None"
                elif hasattr(instance, name):
                    current = repr(getattr(instance, name))
                else:
                    current = None
                if current is not None:
                    lines.append(f"- {name} (default={default}, current={current}): {desc}")
                    continue
            lines.append(f"- {name} (default={default}): {desc}")
        center_info = repr(instance.center) if instance is not None else "tuple[int, int]"
        lines.append(f"- center (không kế thừa, riêng từng widget): {center_info}")
        out = "\n".join(lines)
        if as_text:
            return out
        print(out)

    def describe(self, as_text=False):
        return self.describe_params(instance=self, as_text=as_text)


class Label(_WidgetMixin):
    PARAM_DESCRIPTIONS = {
        "text": "Nội dung chữ hiển thị (hỗ trợ \\n).",
        "font": "Đối tượng pygame.font.Font dùng để render chữ.",
        "parent": "Widget cha (None nếu là gốc). Con chỉ kế thừa size, location, visible.",
        "size": "(w, h, rw, rh); None để tự co theo nội dung.",
        "location": "(x, y, rx, ry): x/y lấy từ cha nếu None; rx/ry tỷ lệ [0..1].",
        "bg_color": "Màu nền RGB/RGBA; None nếu trong suốt.",
        "bg_image": "Ảnh nền của nhãn.",
        "bg_image_fit": "'stretch' hoặc 'cover'.",
        "blur_strength": "Độ mờ nền xuyên thấu (>0 bật blur nhìn thấy phần tử bị che).",
        "blur_tint": "Màu kính phủ (RGBA) lên vùng nền đã mờ.",
        "blur_interval": "Chu kỳ cập nhật blur (1 = mỗi frame).",
        "text_color": "Màu chữ (RGB).",
        "border_color": "Màu viền (None nếu không vẽ).",
        "border_width": "Độ dày viền (px).",
        "border_radius": "Bán kính bo góc (px).",
        "visible": "Hiển thị riêng; hiệu lực = visible & cha.effective_visible.",
        "padding_x": "Đệm ngang (px).",
        "padding_y": "Đệm dọc (px).",
        "align": "'left', 'center', 'right'.",
        "valign": "'top', 'center', 'bottom'.",
        "max_width": "Chiều rộng tối đa trước khi xuống dòng.",
        "line_spacing": "Khoảng cách giữa các dòng (px).",
        "icon": "Icon pygame.Surface.",
        "icon_size": "Kích thước (w, h) scale icon.",
        "icon_pos": "'left', 'right', 'top' hoặc 'center'.",
        "icon_gap": "Khoảng cách icon và chữ (px).",
    }

    def __init__(
        self,
        text,
        font,
        parent=None,
        size=None,
        location=(None, None, 1.0, 1.0),
        bg_color=None,
        bg_image=None,
        bg_image_fit="stretch",
        blur_strength=0,
        blur_tint=(15, 23, 42, 130),
        blur_interval=1,
        text_color=(241, 245, 249),
        border_color=None,
        border_width=0,
        border_radius=10,
        visible=True,
        padding_x=12,
        padding_y=6,
        align="center",
        valign="center",
        max_width=None,
        line_spacing=4,
        icon=None,
        icon_size=None,
        icon_pos="left",
        icon_gap=8,
    ):
        self.text = text
        self.font = font
        self.fixed_size = size is not None
        self.bg_color = bg_color
        self.bg_image = bg_image
        self.bg_image_fit = bg_image_fit
        self.blur_strength = max(0, int(blur_strength))
        self.blur_tint = blur_tint
        self.blur_interval = max(1, int(blur_interval))
        self.text_color = text_color
        self.border_color = border_color
        self.border_width = max(0, int(border_width))
        self.border_radius = max(0, int(border_radius))
        self.padding_x = max(0, int(padding_x))
        self.padding_y = max(0, int(padding_y))
        self.align = align
        self.valign = valign
        self.max_width = max_width
        self.line_spacing = int(line_spacing)
        self.icon_pos = icon_pos
        self.icon_gap = max(0, int(icon_gap))

        self._text_cache = {}
        self._icon_raw = None
        self._icon_size = None
        self._icon_scaled = None

        self._init_tree_state(parent, size, location, visible, default_rect_size=(1, 1))
        if icon is not None:
            self.set_icon(icon, size=icon_size)

    def _wrap_lines(self, limit_w):
        raw = str(self.text).splitlines() or [""]
        if not limit_w or limit_w <= 0:
            return raw
        out = []
        for line in raw:
            words = line.split(" ")
            cur = words[0]
            for w in words[1:]:
                cand = f"{cur} {w}"
                if self.font.size(cand)[0] <= limit_w:
                    cur = cand
                else:
                    out.append(cur)
                    cur = w
            out.append(cur)
        return out

    def _get_text_surface(self, color, limit_w):
        key = (self.text, color, limit_w, self.line_spacing, self.align)
        cached = self._text_cache.get(key)
        if cached is not None:
            return cached
        lines = self._wrap_lines(limit_w)
        surfs = [self.font.render(l if l else " ", True, color) for l in lines]
        w = max((s.get_width() for s in surfs), default=1)
        lh = self.font.get_linesize()
        h = len(surfs) * lh + max(0, len(surfs) - 1) * self.line_spacing
        surf = pygame.Surface((max(1, w), max(1, h)), pygame.SRCALPHA)
        y = 0
        for line, ls in zip(lines, surfs):
            if line:
                x = 0 if self.align == "left" else (w - ls.get_width() if self.align == "right" else (w - ls.get_width()) // 2)
                surf.blit(ls, (x, y))
            y += lh + self.line_spacing
        self._text_cache[key] = surf
        return surf

    def _compute_auto_size(self):
        text_surf = self._get_text_surface(self.text_color, self.max_width) if self.text else None
        icon_surf = self._icon_scaled
        tw, th = text_surf.get_size() if text_surf else (0, 0)
        iw, ih = icon_surf.get_size() if icon_surf else (0, 0)
        if icon_surf and text_surf:
            cw = max(iw, tw) if self.icon_pos in ("top", "center") else iw + self.icon_gap + tw
            ch = (ih + self.icon_gap + th) if self.icon_pos == "top" else max(ih, th)
        elif icon_surf:
            cw, ch = iw, ih
        else:
            cw, ch = tw, th
        return (max(1, cw + self.padding_x * 2), max(1, ch + self.padding_y * 2))

    def set_text(self, text):
        if text != self.text:
            self.text = text
            self._text_cache.clear()
            if not self.fixed_size:
                self.sync_from_parent(recursive=True)

    def set_icon(self, icon, size=None):
        self._icon_raw = icon
        self._icon_size = size
        if icon is None:
            self._icon_scaled = None
        elif size is not None:
            self._icon_scaled = pygame.transform.smoothscale(icon, (max(1, int(size[0])), max(1, int(size[1]))))
        else:
            self._icon_scaled = icon
        if not self.fixed_size:
            self.sync_from_parent(recursive=True)

    def draw(self, screen):
        if not self.effective_visible:
            return
        radius = min(self.border_radius, min(self.rect.width, self.rect.height) // 2)
        self._draw_backdrop(screen, self.rect, radius, bg_src=self.bg_image, fill_color=self.bg_color)

        if self.border_color and self.border_width > 0:
            pygame.draw.rect(screen, self.border_color, self.rect, width=self.border_width, border_radius=radius)

        inner = self.rect.inflate(-self.padding_x * 2, -self.padding_y * 2)
        limit_w = self.max_width if self.max_width else max(1, inner.width)
        text_surf = self._get_text_surface(self.text_color, limit_w) if self.text else None
        icon_surf = self._icon_scaled

        prev_clip = screen.get_clip()
        screen.set_clip(self.rect.clip(prev_clip))
        if icon_surf and not text_surf:
            screen.blit(icon_surf, icon_surf.get_rect(center=inner.center))
        elif text_surf and not icon_surf:
            tx = inner.left + text_surf.get_width() // 2 if self.align == "left" else (
                inner.right - text_surf.get_width() // 2 if self.align == "right" else inner.centerx
            )
            ty = inner.top + text_surf.get_height() // 2 if self.valign == "top" else (
                inner.bottom - text_surf.get_height() // 2 if self.valign == "bottom" else inner.centery
            )
            screen.blit(text_surf, text_surf.get_rect(center=(tx, ty)))
        elif icon_surf and text_surf:
            iw, ih = icon_surf.get_size()
            tw, th = text_surf.get_size()
            if self.icon_pos == "top":
                sy = inner.centery - (ih + self.icon_gap + th) / 2
                screen.blit(icon_surf, icon_surf.get_rect(centerx=inner.centerx, top=sy))
                screen.blit(text_surf, text_surf.get_rect(centerx=inner.centerx, top=sy + ih + self.icon_gap))
            elif self.icon_pos == "right":
                sx = inner.centerx - (tw + self.icon_gap + iw) / 2
                screen.blit(text_surf, text_surf.get_rect(midleft=(sx, inner.centery)))
                screen.blit(icon_surf, icon_surf.get_rect(midleft=(sx + tw + self.icon_gap, inner.centery)))
            elif self.icon_pos == "center":
                screen.blit(icon_surf, icon_surf.get_rect(center=inner.center))
                screen.blit(text_surf, text_surf.get_rect(center=inner.center))
            else:
                sx = inner.centerx - (iw + self.icon_gap + tw) / 2
                screen.blit(icon_surf, icon_surf.get_rect(midleft=(sx, inner.centery)))
                screen.blit(text_surf, text_surf.get_rect(midleft=(sx + iw + self.icon_gap, inner.centery)))
        screen.set_clip(prev_clip)


class Button(_WidgetMixin):
    PARAM_DESCRIPTIONS = {
        "text": "Nội dung chữ hiển thị trên nút.",
        "font": "Đối tượng pygame.font.Font dùng để render chữ.",
        "parent": "Widget cha (None nếu là gốc). Con chỉ kế thừa size, location, visible.",
        "size": "(w, h, rw, rh): w/h lấy từ cha nếu None; rw/rh tỷ lệ [0..1].",
        "location": "(x, y, rx, ry): x/y lấy từ cha nếu None; rx/ry tỷ lệ [0..1].",
        "on_click": "Callback khi nhấn và thả chuột trái trên nút.",
        "bg_color": "Màu nền mặc định (RGB/RGBA).",
        "hover_color": "Màu nền khi hover.",
        "pressed_color": "Màu nền khi nhấn giữ.",
        "disabled_color": "Màu nền khi enabled=False.",
        "bg_image": "Ảnh nền mặc định.",
        "bg_hover_image": "Ảnh nền khi hover.",
        "bg_pressed_image": "Ảnh nền khi nhấn giữ.",
        "bg_disabled_image": "Ảnh nền khi disabled.",
        "bg_image_fit": "'stretch' hoặc 'cover'.",
        "blur_strength": "Độ mờ nền xuyên thấu (>0 bật blur nhìn thấy phần tử bị che).",
        "blur_tint": "Màu kính phủ (RGBA) lên vùng nền đã mờ.",
        "blur_interval": "Chu kỳ cập nhật blur (1 = mỗi frame).",
        "text_color": "Màu chữ bình thường/hover/pressed.",
        "disabled_text_color": "Màu chữ khi disabled.",
        "border_color": "Màu viền (None nếu không vẽ).",
        "border_width": "Độ dày viền (px).",
        "border_radius": "Bán kính bo góc (px).",
        "enabled": "Bật/tắt tương tác.",
        "visible": "Hiển thị riêng; hiệu lực = visible & cha.effective_visible.",
        "press_offset": "Độ nhún trục Y (px) khi ấn giữ.",
        "padding_x": "Đệm ngang (px).",
        "padding_y": "Đệm dọc (px).",
        "icon": "Icon pygame.Surface.",
        "icon_size": "Kích thước (w, h) scale icon.",
        "icon_pos": "'left', 'right', 'top' hoặc 'center'.",
        "icon_gap": "Khoảng cách icon và chữ (px).",
        "icon_disabled_alpha": "Độ mờ (0-255) của icon/ảnh nền disabled.",
    }

    def __init__(
        self,
        text,
        font,
        parent=None,
        size=(None, None, 1.0, 1.0),
        location=(None, None, 1.0, 1.0),
        on_click=None,
        bg_color=(55, 65, 81),
        hover_color=(79, 134, 247),
        pressed_color=(37, 99, 235),
        disabled_color=(35, 39, 46),
        bg_image=None,
        bg_hover_image=None,
        bg_pressed_image=None,
        bg_disabled_image=None,
        bg_image_fit="stretch",
        blur_strength=0,
        blur_tint=(15, 23, 42, 130),
        blur_interval=1,
        text_color=(255, 255, 255),
        disabled_text_color=(130, 136, 148),
        border_color=None,
        border_width=0,
        border_radius=12,
        enabled=True,
        visible=True,
        press_offset=2,
        padding_x=16,
        padding_y=8,
        icon=None,
        icon_size=None,
        icon_pos="left",
        icon_gap=8,
        icon_disabled_alpha=110,
    ):
        self.text = text
        self.font = font
        self.on_click = on_click
        self.fixed_size = True

        self.bg_color = bg_color
        self.hover_color = hover_color
        self.pressed_color = pressed_color
        self.disabled_color = disabled_color
        self.bg_image_fit = bg_image_fit
        self.bg_images = {
            "normal": bg_image,
            "hover": bg_hover_image,
            "pressed": bg_pressed_image,
            "disabled": bg_disabled_image,
        }
        self.blur_strength = max(0, int(blur_strength))
        self.blur_tint = blur_tint
        self.blur_interval = max(1, int(blur_interval))

        self.text_color = text_color
        self.disabled_text_color = disabled_text_color
        self.border_color = border_color
        self.border_width = max(0, int(border_width))
        self.border_radius = max(0, int(border_radius))
        self.enabled = bool(enabled)
        self.press_offset = int(press_offset)
        self.padding_x = max(0, int(padding_x))
        self.padding_y = max(0, int(padding_y))
        self.icon_pos = icon_pos
        self.icon_gap = max(0, int(icon_gap))
        self.icon_disabled_alpha = max(0, min(255, int(icon_disabled_alpha)))

        self.hovered = False
        self.pressed = False
        self._label_cache = {}
        self._icon_raw = None
        self._icon_size = None
        self._icon_scaled = None
        self._icon_disabled = None

        self._init_tree_state(parent, size, location, visible, default_rect_size=(180, 54))
        if icon is not None:
            self.set_icon(icon, size=icon_size)

    def reset_interaction(self):
        self.hovered = False
        self.pressed = False

    def set_enabled(self, enabled):
        self.enabled = bool(enabled)
        if not self.enabled:
            self.reset_interaction()

    def set_text(self, text):
        if text != self.text:
            self.text = text
            self._label_cache.clear()

    def set_icon(self, icon, size=None):
        self._icon_raw = icon
        self._icon_size = size
        self._icon_scaled = None
        self._icon_disabled = None
        if icon is None:
            return
        scaled = pygame.transform.smoothscale(icon, (max(1, int(size[0])), max(1, int(size[1])))) if size else icon
        self._icon_scaled = scaled
        disabled = scaled.copy()
        if disabled.get_flags() & pygame.SRCALPHA:
            alpha_layer = pygame.Surface(disabled.get_size(), pygame.SRCALPHA)
            alpha_layer.fill((255, 255, 255, self.icon_disabled_alpha))
            disabled.blit(alpha_layer, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
        else:
            disabled.set_alpha(self.icon_disabled_alpha)
        self._icon_disabled = disabled

    def _get_label(self, fg_color):
        if not self.text:
            return None
        key = (self.text, fg_color)
        surf = self._label_cache.get(key)
        if surf is None:
            surf = self.font.render(self.text, True, fg_color)
            self._label_cache[key] = surf
        return surf

    def handle_event(self, event, pos_transform=None):
        if not self.effective_visible or not self.enabled:
            return False
        pos = (
            pos_transform(event.pos)
            if (callable(pos_transform) and hasattr(event, "pos"))
            else getattr(event, "pos", None)
        )
        if event.type == pygame.MOUSEMOTION and pos is not None:
            self.hovered = self.rect.collidepoint(pos)
        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1 and pos is not None:
            if self.rect.collidepoint(pos):
                self.hovered = True
                self.pressed = True
        elif event.type == pygame.MOUSEBUTTONUP and event.button == 1 and pos is not None:
            was_pressed = self.pressed
            self.pressed = False
            self.hovered = self.rect.collidepoint(pos)
            if was_pressed and self.hovered:
                if callable(self.on_click):
                    self.on_click()
                return True
        elif event.type == pygame.WINDOWLEAVE:
            self.reset_interaction()
        return False

    def draw(self, screen):
        if not self.effective_visible:
            return
        if not self.enabled:
            state, fill_color, fg_color = "disabled", self.disabled_color, self.disabled_text_color
        elif self.pressed:
            state, fill_color, fg_color = "pressed", self.pressed_color, self.text_color
        elif self.hovered:
            state, fill_color, fg_color = "hover", self.hover_color, self.text_color
        else:
            state, fill_color, fg_color = "normal", self.bg_color, self.text_color

        draw_rect = self.rect.move(0, self.press_offset) if (self.enabled and self.pressed) else self.rect
        radius = min(self.border_radius, min(draw_rect.width, draw_rect.height) // 2)
        bg_src = self.bg_images.get(state) or self.bg_images.get("normal")
        dim_alpha = self.icon_disabled_alpha if (state == "disabled" and self.bg_images.get("disabled") is None) else None

        self._draw_backdrop(screen, draw_rect, radius, bg_src=bg_src, fill_color=fill_color, dim_alpha=dim_alpha)

        if self.border_color and self.border_width > 0:
            pygame.draw.rect(screen, self.border_color, draw_rect, width=self.border_width, border_radius=radius)

        icon_surf = self._icon_scaled if self.enabled else self._icon_disabled
        label_surf = self._get_label(fg_color)

        prev_clip = screen.get_clip()
        screen.set_clip(draw_rect.inflate(-self.padding_x * 2, -self.padding_y * 2).clip(prev_clip))
        if icon_surf and not label_surf:
            screen.blit(icon_surf, icon_surf.get_rect(center=draw_rect.center))
        elif label_surf and not icon_surf:
            screen.blit(label_surf, label_surf.get_rect(center=draw_rect.center))
        elif icon_surf and label_surf:
            iw, ih = icon_surf.get_size()
            lw, lh = label_surf.get_size()
            if self.icon_pos == "top":
                sy = draw_rect.centery - (ih + self.icon_gap + lh) / 2
                screen.blit(icon_surf, icon_surf.get_rect(centerx=draw_rect.centerx, top=sy))
                screen.blit(label_surf, label_surf.get_rect(centerx=draw_rect.centerx, top=sy + ih + self.icon_gap))
            elif self.icon_pos == "right":
                sx = draw_rect.centerx - (lw + self.icon_gap + iw) / 2
                screen.blit(label_surf, label_surf.get_rect(midleft=(sx, draw_rect.centery)))
                screen.blit(icon_surf, icon_surf.get_rect(midleft=(sx + lw + self.icon_gap, draw_rect.centery)))
            elif self.icon_pos == "center":
                screen.blit(icon_surf, icon_surf.get_rect(center=draw_rect.center))
            else:
                sx = draw_rect.centerx - (iw + self.icon_gap + lw) / 2
                screen.blit(icon_surf, icon_surf.get_rect(midleft=(sx, draw_rect.centery)))
                screen.blit(label_surf, label_surf.get_rect(midleft=(sx + iw + self.icon_gap, draw_rect.centery)))
        screen.set_clip(prev_clip)


class Frame(_WidgetMixin):
    PARAM_DESCRIPTIONS = {
        "parent": "Cha (None nếu gốc). Con chỉ kế thừa size, location, visible.",
        "size": "(w, h, rw, rh): kích thước khung.",
        "location": "(x, y, rx, ry): tâm khung.",
        "visible": "Hiển thị riêng; hiệu lực = visible & cha.effective_visible.",
        "bg_color": "Màu nền RGB/RGBA; None nếu trong suốt.",
        "bg_image": "Ảnh nền của khung.",
        "bg_image_fit": "'stretch' hoặc 'cover'.",
        "blur_strength": "Độ mờ nền xuyên thấu (>0 bật blur nhìn thấy phần tử bị che).",
        "blur_tint": "Màu kính phủ (RGBA) lên vùng nền đã mờ.",
        "blur_interval": "Chu kỳ cập nhật blur (1 = mỗi frame).",
        "border_color": "Màu viền (None nếu không vẽ).",
        "border_width": "Độ dày viền (px).",
        "border_radius": "Bán kính bo góc (px).",
        "padding_x": "Đệm ngang bên trong (px).",
        "padding_y": "Đệm dọc bên trong (px).",
        "clip_children": "Cắt các widget con lọt ra ngoài khung.",
    }

    def __init__(
        self,
        parent=None,
        size=(None, None, 1.0, 1.0),
        location=(None, None, 1.0, 1.0),
        visible=True,
        bg_color=(30, 41, 59),
        bg_image=None,
        bg_image_fit="stretch",
        blur_strength=0,
        blur_tint=(15, 23, 42, 130),
        blur_interval=1,
        border_color=(71, 85, 105),
        border_width=1,
        border_radius=12,
        padding_x=12,
        padding_y=12,
        clip_children=True,
    ):
        self.fixed_size = True
        self.widgets = []
        self.bg_color = bg_color
        self.bg_image = bg_image
        self.bg_image_fit = bg_image_fit
        self.blur_strength = max(0, int(blur_strength))
        self.blur_tint = blur_tint
        self.blur_interval = max(1, int(blur_interval))
        self.border_color = border_color
        self.border_width = max(0, int(border_width))
        self.border_radius = max(0, int(border_radius))
        self.padding_x = max(0, int(padding_x))
        self.padding_y = max(0, int(padding_y))
        self.clip_children = bool(clip_children)

        self._init_tree_state(parent, size, location, visible, default_rect_size=(320, 200))

    def add_widget(self, widget, attach_parent=True):
        if widget not in self.widgets:
            self.widgets.append(widget)
        if attach_parent and hasattr(widget, "set_parent"):
            widget.set_parent(self, sync=True)
        return widget

    def remove_widget(self, widget):
        if widget in self.widgets:
            self.widgets.remove(widget)
        if getattr(widget, "parent", None) is self and hasattr(widget, "set_parent"):
            widget.set_parent(None, sync=False)

    def handle_event(self, event, pos_transform=None):
        if not self.effective_visible:
            return False
        if event.type == pygame.WINDOWLEAVE:
            for widget in self.widgets:
                if hasattr(widget, "reset_interaction"):
                    widget.reset_interaction()
            return False
        pos = (
            pos_transform(event.pos)
            if (callable(pos_transform) and hasattr(event, "pos"))
            else getattr(event, "pos", None)
        )
        if pos is not None and self.clip_children and event.type in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP):
            if not self.rect.collidepoint(pos):
                return False
        for widget in reversed(self.widgets):
            if hasattr(widget, "handle_event"):
                if widget.handle_event(event, pos_transform=pos_transform):
                    return True
        return False

    def update(self, dt):
        if not self.effective_visible:
            return
        for widget in self.widgets:
            if hasattr(widget, "update"):
                widget.update(dt)

    def draw(self, screen):
        if not self.effective_visible:
            return
        radius = min(self.border_radius, min(self.rect.width, self.rect.height) // 2)
        self._draw_backdrop(screen, self.rect, radius, bg_src=self.bg_image, fill_color=self.bg_color)

        if self.border_color and self.border_width > 0:
            pygame.draw.rect(screen, self.border_color, self.rect, width=self.border_width, border_radius=radius)

        prev_clip = screen.get_clip()
        if self.clip_children:
            inner = self.rect.inflate(-self.padding_x * 2, -self.padding_y * 2)
            screen.set_clip(inner.clip(prev_clip))

        for widget in self.widgets:
            if hasattr(widget, "draw"):
                widget.draw(screen)

        screen.set_clip(prev_clip)


class Screen(_WidgetMixin):
    PARAM_DESCRIPTIONS = {
        "title": "Tiêu đề cửa sổ Pygame.",
        "parent": "Cha (None nếu gốc). Con chỉ kế thừa size, location, visible.",
        "size": "(w, h, rw, rh): kích thước màn hình.",
        "location": "(x, y, rx, ry): tâm mặc định của màn hình.",
        "visible": "Hiển thị riêng; hiệu lực = visible & cha.effective_visible.",
        "fps": "Giới hạn FPS (0 để không giới hạn).",
        "flags": "Cờ pygame.display.set_mode.",
        "clear_color": "Màu nền xóa khung hình (RGB/RGBA).",
        "bg_image": "Ảnh nền toàn màn hình.",
        "bg_image_fit": "'stretch' hoặc 'cover'.",
        "blur_strength": "Độ mờ nền xuyên thấu khi vẽ lên target_surface (own_window=False).",
        "blur_tint": "Màu kính phủ (RGBA) khi bật blur.",
        "blur_interval": "Chu kỳ cập nhật blur (1 = mỗi frame).",
        "border_color": "Màu viền (None nếu không vẽ).",
        "border_width": "Độ dày viền (px).",
        "border_radius": "Bán kính bo góc (px).",
        "own_window": "True tạo cửa sổ display; False làm layer/panel ảo.",
    }

    def __init__(
        self,
        title="Pygame Screen",
        parent=None,
        size=(800, 600, 1.0, 1.0),
        location=(400, 300, 1.0, 1.0),
        visible=True,
        fps=60,
        flags=0,
        clear_color=(15, 23, 42),
        bg_image=None,
        bg_image_fit="stretch",
        blur_strength=0,
        blur_tint=(15, 23, 42, 130),
        blur_interval=1,
        border_color=None,
        border_width=0,
        border_radius=0,
        own_window=True,
    ):
        self.title = title
        self.fixed_size = True
        self.widgets = []
        self.fps = max(0, int(fps))
        self.flags = flags
        self.clear_color = clear_color
        self.bg_image = bg_image
        self.bg_image_fit = bg_image_fit
        self.blur_strength = max(0, int(blur_strength))
        self.blur_tint = blur_tint
        self.blur_interval = max(1, int(blur_interval))
        self.border_color = border_color
        self.border_width = max(0, int(border_width))
        self.border_radius = max(0, int(border_radius))
        self.own_window = bool(own_window)

        self.surface = None
        self.clock = pygame.time.Clock()
        self.running = False

        self._init_tree_state(parent, size, location, visible, default_rect_size=(800, 600))
        if self.own_window:
            self.init_display()

    def init_display(self):
        if not pygame.get_init():
            pygame.init()
        self.surface = pygame.display.set_mode(self.rect.size, self.flags)
        pygame.display.set_caption(self.title)

    def sync_from_parent(self, recursive=True):
        old_size = self.rect.size
        super().sync_from_parent(recursive=False)
        if self.rect.size != old_size:
            if self.own_window and pygame.display.get_init():
                self.surface = pygame.display.set_mode(self.rect.size, self.flags)
            elif not self.own_window:
                self.surface = pygame.Surface(self.rect.size, pygame.SRCALPHA)
        if recursive:
            for child in self.children:
                if hasattr(child, "sync_from_parent"):
                    child.sync_from_parent(recursive=True)

    def add_widget(self, widget, attach_parent=True):
        if widget not in self.widgets:
            self.widgets.append(widget)
        if attach_parent and hasattr(widget, "set_parent"):
            widget.set_parent(self, sync=True)
        return widget

    def remove_widget(self, widget):
        if widget in self.widgets:
            self.widgets.remove(widget)
        if getattr(widget, "parent", None) is self and hasattr(widget, "set_parent"):
            widget.set_parent(None, sync=False)

    def handle_events(self, events=None, pos_transform=None):
        if events is None:
            events = pygame.event.get()
        for event in events:
            if event.type == pygame.QUIT:
                self.running = False
                continue
            if not self.effective_visible:
                continue
            for widget in reversed(self.widgets):
                if hasattr(widget, "handle_event"):
                    if widget.handle_event(event, pos_transform=pos_transform):
                        break

    def update(self, dt):
        if not self.effective_visible:
            return
        for widget in self.widgets:
            if hasattr(widget, "update"):
                widget.update(dt)

    def draw(self, target_surface=None):
        if not self.effective_visible:
            return
        canvas = target_surface or self.surface
        if canvas is None:
            return

        if target_surface is None:
            draw_rect = pygame.Rect(0, 0, self.rect.width, self.rect.height)
            radius = min(self.border_radius, min(draw_rect.width, draw_rect.height) // 2)
            bg_surf = self._build_rounded_bg(
                self.bg_image, draw_rect.width, draw_rect.height, radius,
                ("bg", id(self.bg_image), draw_rect.width, draw_rect.height, radius, self.bg_image_fit, None),
            ) if self.bg_image is not None else None
            if bg_surf is not None:
                canvas.blit(bg_surf, draw_rect.topleft)
            elif self.clear_color is not None:
                canvas.fill(self.clear_color[:3])
        else:
            radius = min(self.border_radius, min(self.rect.width, self.rect.height) // 2)
            self._draw_backdrop(canvas, self.rect, radius, bg_src=self.bg_image, fill_color=self.clear_color)

        for widget in self.widgets:
            if hasattr(widget, "draw"):
                widget.draw(canvas)

        if self.border_color and self.border_width > 0:
            border_rect = pygame.Rect(0, 0, self.rect.width, self.rect.height) if target_surface is None else self.rect
            pygame.draw.rect(canvas, self.border_color, border_rect, width=self.border_width, border_radius=radius)

        if self.own_window and target_surface is None:
            pygame.display.flip()

    def run(self, on_frame=None):
        if self.own_window and self.surface is None:
            self.init_display()
        self.running = True
        while self.running:
            dt = min(self.clock.tick(self.fps) / 1000.0, 0.05) if self.fps > 0 else 0.0
            self.handle_events()
            self.update(dt)
            if callable(on_frame):
                on_frame(self, dt)
            self.draw()
        if self.own_window:
            pygame.quit()


class TextBox(_WidgetMixin):
    PARAM_DESCRIPTIONS = {
        "text": "Nội dung hiện tại trong ô nhập.",
        "font": "Đối tượng pygame.font.Font dùng để render chữ.",
        "parent": "Cha (None nếu gốc). Con chỉ kế thừa size, location, visible.",
        "size": "(w, h, rw, rh): kích thước ô nhập.",
        "location": "(x, y, rx, ry): tâm ô nhập.",
        "placeholder": "Chữ gợi ý khi ô đang rỗng.",
        "placeholder_color": "Màu chữ gợi ý (RGB).",
        "text_color": "Màu chữ khi bình thường/focus (RGB).",
        "disabled_text_color": "Màu chữ khi enabled=False.",
        "bg_color": "Màu nền RGB/RGBA khi không có ảnh nền.",
        "focused_bg_color": "Màu nền khi đang focus (RGB/RGBA).",
        "disabled_color": "Màu nền khi enabled=False.",
        "bg_image": "Ảnh nền của ô nhập.",
        "bg_image_fit": "'stretch' hoặc 'cover'.",
        "blur_strength": "Độ mờ nền xuyên thấu (>0 bật blur nhìn thấy phần tử bị che).",
        "blur_tint": "Màu kính phủ (RGBA) lên vùng nền đã mờ.",
        "blur_interval": "Chu kỳ cập nhật blur (1 = mỗi frame).",
        "border_color": "Màu viền bình thường.",
        "focused_border_color": "Màu viền khi đang focus.",
        "border_width": "Độ dày viền (px).",
        "border_radius": "Bán kính bo góc (px).",
        "padding_x": "Đệm ngang bên trong (px).",
        "padding_y": "Đệm dọc bên trong (px).",
        "max_length": "Giới hạn số ký tự (None = không giới hạn).",
        "multiline": "True cho phép nhiều dòng; False là 1 dòng (Enter gọi on_submit).",
        "password": "True để hiển thị dạng mật khẩu (dùng mask_char).",
        "mask_char": "Ký tự che khi password=True.",
        "readonly": "True chỉ cho xem/bôi đen/copy, không sửa.",
        "enabled": "Bật/tắt tương tác.",
        "visible": "Hiển thị riêng; hiệu lực = visible & cha.effective_visible.",
        "cursor_color": "Màu con trỏ (RGB).",
        "selection_color": "Màu vùng bôi đen (RGBA).",
        "on_change": "Callback(text) khi nội dung thay đổi.",
        "on_submit": "Callback(text) khi nhấn Enter (hoặc Ctrl+Enter ở multiline).",
    }

    def __init__(
        self,
        text="",
        font=None,
        parent=None,
        size=(260, 44, 1.0, 1.0),
        location=(None, None, 1.0, 1.0),
        placeholder="",
        placeholder_color=(148, 163, 184),
        text_color=(248, 250, 252),
        disabled_text_color=(100, 116, 139),
        bg_color=(30, 41, 59),
        focused_bg_color=(38, 52, 74),
        disabled_color=(24, 30, 42),
        bg_image=None,
        bg_image_fit="stretch",
        blur_strength=0,
        blur_tint=(15, 23, 42, 130),
        blur_interval=1,
        border_color=(71, 85, 105),
        focused_border_color=(96, 165, 250),
        border_width=2,
        border_radius=10,
        padding_x=12,
        padding_y=8,
        max_length=None,
        multiline=False,
        password=False,
        mask_char="•",
        readonly=False,
        enabled=True,
        visible=True,
        cursor_color=(248, 250, 252),
        selection_color=(59, 130, 246, 120),
        on_change=None,
        on_submit=None,
    ):
        self.text = str(text)
        self.font = font
        self.fixed_size = True

        self.placeholder = str(placeholder)
        self.placeholder_color = placeholder_color
        self.text_color = text_color
        self.disabled_text_color = disabled_text_color

        self.bg_color = bg_color
        self.focused_bg_color = focused_bg_color
        self.disabled_color = disabled_color
        self.bg_image = bg_image
        self.bg_image_fit = bg_image_fit
        self.blur_strength = max(0, int(blur_strength))
        self.blur_tint = blur_tint
        self.blur_interval = max(1, int(blur_interval))

        self.border_color = border_color
        self.focused_border_color = focused_border_color
        self.border_width = max(0, int(border_width))
        self.border_radius = max(0, int(border_radius))
        self.padding_x = max(0, int(padding_x))
        self.padding_y = max(0, int(padding_y))

        self.max_length = None if max_length is None else max(0, int(max_length))
        self.multiline = bool(multiline)
        self.password = bool(password)
        self.mask_char = (mask_char or "•")[0]
        self.readonly = bool(readonly)
        self.enabled = bool(enabled)

        self.cursor_color = cursor_color
        self.selection_color = selection_color
        self.on_change = on_change
        self.on_submit = on_submit

        self.focused = False
        self.hovered = False
        self.dragging = False
        self.cursor_pos = len(self.text)
        self.selection_anchor = None
        self.scroll_x = 0
        self.scroll_y = 0
        self._blink_timer = 0.0
        self._cursor_visible = True
        self._line_cache = {}

        self._init_tree_state(parent, size, location, visible, default_rect_size=(260, 44))

    def reset_interaction(self):
        self.focused = False
        self.hovered = False
        self.dragging = False
        self.selection_anchor = None
        self._cursor_visible = False

    def set_enabled(self, enabled):
        self.enabled = bool(enabled)
        if not self.enabled:
            self.reset_interaction()

    def set_text(self, text, trigger_callback=False):
        new_text = str(text)
        if not self.multiline:
            new_text = new_text.replace("\r\n", " ").replace("\n", " ").replace("\r", " ")
        if self.max_length is not None:
            new_text = new_text[: self.max_length]
        changed = new_text != self.text
        self.text = new_text
        self.cursor_pos = max(0, min(len(self.text), self.cursor_pos))
        self.selection_anchor = None
        self._line_cache.clear()
        if changed and trigger_callback and callable(self.on_change):
            self.on_change(self.text)

    def _display_text(self):
        if self.password and not self.multiline:
            return self.mask_char * len(self.text)
        if self.password and self.multiline:
            return "".join(ch if ch == "\n" else self.mask_char for ch in self.text)
        return self.text

    def _get_lines(self):
        disp = self._display_text()
        lines = disp.split("\n") if self.multiline else [disp]
        return lines

    def _render_line(self, line_text, color):
        if self.font is None:
            return pygame.Surface((1, 1), pygame.SRCALPHA)
        key = (line_text, color)
        surf = self._line_cache.get(key)
        if surf is None:
            surf = self.font.render(line_text if line_text else " ", True, color)
            self._line_cache[key] = surf
        return surf

    def _selection_range(self):
        if self.selection_anchor is None or self.selection_anchor == self.cursor_pos:
            return None
        return (min(self.selection_anchor, self.cursor_pos), max(self.selection_anchor, self.cursor_pos))

    def _delete_selection(self):
        rng = self._selection_range()
        if rng is None:
            return False
        start, end = rng
        self.text = self.text[:start] + self.text[end:]
        self.cursor_pos = start
        self.selection_anchor = None
        self._line_cache.clear()
        return True

    def _index_to_line_col(self, idx):
        idx = max(0, min(len(self.text), idx))
        if not self.multiline:
            return 0, idx
        prefix = self.text[:idx]
        line_idx = prefix.count("\n")
        last_nl = prefix.rfind("\n")
        col_idx = idx if last_nl == -1 else idx - last_nl - 1
        return line_idx, col_idx

    def _line_col_to_index(self, line_idx, col_idx):
        if not self.multiline:
            return max(0, min(len(self.text), col_idx))
        lines = self.text.split("\n")
        line_idx = max(0, min(len(lines) - 1, line_idx))
        col_idx = max(0, min(len(lines[line_idx]), col_idx))
        offset = sum(len(lines[i]) + 1 for i in range(line_idx))
        return offset + col_idx

    def _pos_to_index(self, pos):
        if self.font is None:
            return len(self.text)
        inner = self.rect.inflate(-self.padding_x * 2, -self.padding_y * 2)
        lines = self._get_lines()
        line_h = self.font.get_linesize()

        if self.multiline:
            rel_y = pos[1] - inner.top + self.scroll_y
            line_idx = max(0, min(len(lines) - 1, int(rel_y // max(1, line_h))))
        else:
            line_idx = 0

        line_str = lines[line_idx]
        rel_x = pos[0] - inner.left + self.scroll_x
        best_col = 0
        best_dist = abs(rel_x)
        for col in range(1, len(line_str) + 1):
            w = self.font.size(line_str[:col])[0]
            dist = abs(rel_x - w)
            if dist <= best_dist:
                best_dist = dist
                best_col = col
            else:
                break
        return self._line_col_to_index(line_idx, best_col)

    def _ensure_cursor_visible(self):
        if self.font is None:
            return
        inner = self.rect.inflate(-self.padding_x * 2, -self.padding_y * 2)
        line_idx, col_idx = self._index_to_line_col(self.cursor_pos)
        lines = self._get_lines()
        line_str = lines[line_idx] if line_idx < len(lines) else ""
        cursor_x = self.font.size(line_str[:col_idx])[0]

        if cursor_x - self.scroll_x > inner.width - 4:
            self.scroll_x = cursor_x - (inner.width - 4)
        elif cursor_x - self.scroll_x < 0:
            self.scroll_x = cursor_x
        self.scroll_x = max(0, int(self.scroll_x))

        if self.multiline:
            line_h = self.font.get_linesize()
            cursor_y = line_idx * line_h
            if cursor_y - self.scroll_y + line_h > inner.height:
                self.scroll_y = cursor_y + line_h - inner.height
            elif cursor_y - self.scroll_y < 0:
                self.scroll_y = cursor_y
            self.scroll_y = max(0, int(self.scroll_y))
        else:
            self.scroll_y = 0

    def _get_clipboard_text(self):
        if not pygame.scrap.get_init():
            try:
                pygame.scrap.init()
            except Exception:
                return ""
        try:
            raw = pygame.scrap.get(pygame.SCRAP_TEXT)
            if not raw:
                return ""
            return raw.decode("utf-8", errors="ignore").replace("\x00", "")
        except Exception:
            return ""

    def _set_clipboard_text(self, value):
        if not pygame.scrap.get_init():
            try:
                pygame.scrap.init()
            except Exception:
                return
        try:
            pygame.scrap.put(pygame.SCRAP_TEXT, value.encode("utf-8"))
        except Exception:
            pass

    def _insert_text(self, chunk):
        if self.readonly or not chunk:
            return False
        if not self.multiline:
            chunk = chunk.replace("\r\n", " ").replace("\n", " ").replace("\r", " ")
        self._delete_selection()
        if self.max_length is not None:
            remain = max(0, self.max_length - len(self.text))
            chunk = chunk[:remain]
        if not chunk:
            return False
        self.text = self.text[: self.cursor_pos] + chunk + self.text[self.cursor_pos :]
        self.cursor_pos += len(chunk)
        self._line_cache.clear()
        self._ensure_cursor_visible()
        if callable(self.on_change):
            self.on_change(self.text)
        return True

    def handle_event(self, event, pos_transform=None):
        if not self.effective_visible or not self.enabled:
            return False

        pos = (
            pos_transform(event.pos)
            if (callable(pos_transform) and hasattr(event, "pos"))
            else getattr(event, "pos", None)
        )

        if event.type == pygame.WINDOWLEAVE:
            self.hovered = False
            self.dragging = False
            return False

        if event.type == pygame.MOUSEMOTION and pos is not None:
            self.hovered = self.rect.collidepoint(pos)
            if self.dragging:
                self.cursor_pos = self._pos_to_index(pos)
                self._ensure_cursor_visible()
                return True

        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1 and pos is not None:
            if self.rect.collidepoint(pos):
                self.focused = True
                self.hovered = True
                self.dragging = True
                self.cursor_pos = self._pos_to_index(pos)
                self.selection_anchor = self.cursor_pos
                self._blink_timer = 0.0
                self._cursor_visible = True
                self._ensure_cursor_visible()
                return True
            self.focused = False
            self.dragging = False
            self.selection_anchor = None

        elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
            if self.dragging:
                self.dragging = False
                return True

        elif event.type == pygame.KEYDOWN and self.focused:
            mods = pygame.key.get_mods()
            ctrl = bool(mods & (pygame.KMOD_CTRL | pygame.KMOD_META))
            shift = bool(mods & pygame.KMOD_SHIFT)

            if event.key == pygame.K_ESCAPE:
                self.focused = False
                self.selection_anchor = None
                return True

            if ctrl and event.key == pygame.K_a:
                self.selection_anchor = 0
                self.cursor_pos = len(self.text)
                self._ensure_cursor_visible()
                return True

            if ctrl and event.key == pygame.K_c:
                rng = self._selection_range()
                if rng is not None:
                    self._set_clipboard_text(self.text[rng[0] : rng[1]])
                return True

            if ctrl and event.key == pygame.K_x and not self.readonly:
                rng = self._selection_range()
                if rng is not None:
                    self._set_clipboard_text(self.text[rng[0] : rng[1]])
                    self._delete_selection()
                    if callable(self.on_change):
                        self.on_change(self.text)
                return True

            if ctrl and event.key == pygame.K_v and not self.readonly:
                clip = self._get_clipboard_text()
                if clip:
                    self._insert_text(clip)
                return True

            if event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                if self.multiline and not ctrl and not self.readonly:
                    self._insert_text("\n")
                elif callable(self.on_submit):
                    self.on_submit(self.text)
                return True

            if event.key == pygame.K_BACKSPACE and not self.readonly:
                if not self._delete_selection() and self.cursor_pos > 0:
                    self.text = self.text[: self.cursor_pos - 1] + self.text[self.cursor_pos :]
                    self.cursor_pos -= 1
                    self._line_cache.clear()
                self._ensure_cursor_visible()
                if callable(self.on_change):
                    self.on_change(self.text)
                return True

            if event.key == pygame.K_DELETE and not self.readonly:
                if not self._delete_selection() and self.cursor_pos < len(self.text):
                    self.text = self.text[: self.cursor_pos] + self.text[self.cursor_pos + 1 :]
                    self._line_cache.clear()
                self._ensure_cursor_visible()
                if callable(self.on_change):
                    self.on_change(self.text)
                return True

            if event.key in (pygame.K_LEFT, pygame.K_RIGHT, pygame.K_UP, pygame.K_DOWN, pygame.K_HOME, pygame.K_END):
                if shift and self.selection_anchor is None:
                    self.selection_anchor = self.cursor_pos
                if event.key == pygame.K_LEFT:
                    self.cursor_pos = max(0, self.cursor_pos - 1)
                elif event.key == pygame.K_RIGHT:
                    self.cursor_pos = min(len(self.text), self.cursor_pos + 1)
                elif event.key == pygame.K_HOME:
                    line_idx, _ = self._index_to_line_col(self.cursor_pos)
                    self.cursor_pos = self._line_col_to_index(line_idx, 0)
                elif event.key == pygame.K_END:
                    line_idx, _ = self._index_to_line_col(self.cursor_pos)
                    lines = self.text.split("\n") if self.multiline else [self.text]
                    self.cursor_pos = self._line_col_to_index(line_idx, len(lines[line_idx]))
                elif event.key == pygame.K_UP and self.multiline:
                    line_idx, col_idx = self._index_to_line_col(self.cursor_pos)
                    self.cursor_pos = self._line_col_to_index(line_idx - 1, col_idx)
                elif event.key == pygame.K_DOWN and self.multiline:
                    line_idx, col_idx = self._index_to_line_col(self.cursor_pos)
                    self.cursor_pos = self._line_col_to_index(line_idx + 1, col_idx)
                if not shift:
                    self.selection_anchor = None
                self._blink_timer = 0.0
                self._cursor_visible = True
                self._ensure_cursor_visible()
                return True

        elif event.type == pygame.TEXTINPUT and self.focused and not self.readonly:
            if event.text:
                self._insert_text(event.text)
                self._blink_timer = 0.0
                self._cursor_visible = True
                return True

        return False

    def update(self, dt):
        if not self.effective_visible or not self.enabled or not self.focused or self.readonly:
            self._cursor_visible = False
            return
        self._blink_timer += dt
        if self._blink_timer >= 0.5:
            self._blink_timer %= 0.5
            self._cursor_visible = not self._cursor_visible

    def draw(self, screen):
        if not self.effective_visible:
            return

        radius = min(self.border_radius, min(self.rect.width, self.rect.height) // 2)
        if not self.enabled:
            fill_color = self.disabled_color
            fg_color = self.disabled_text_color
            border_col = self.border_color
        elif self.focused:
            fill_color = self.focused_bg_color
            fg_color = self.text_color
            border_col = self.focused_border_color or self.border_color
        else:
            fill_color = self.bg_color
            fg_color = self.text_color
            border_col = self.border_color

        self._draw_backdrop(screen, self.rect, radius, bg_src=self.bg_image, fill_color=fill_color)

        if border_col and self.border_width > 0:
            pygame.draw.rect(screen, border_col, self.rect, width=self.border_width, border_radius=radius)

        if self.font is None:
            return

        inner = self.rect.inflate(-self.padding_x * 2, -self.padding_y * 2)
        prev_clip = screen.get_clip()
        screen.set_clip(inner.clip(prev_clip))

        line_h = self.font.get_linesize()
        lines = self._get_lines()

        if not self.text and self.placeholder and not self.focused:
            ph_surf = self._render_line(self.placeholder, self.placeholder_color)
            ph_y = inner.top if self.multiline else inner.centery - ph_surf.get_height() // 2
            screen.blit(ph_surf, (inner.left - self.scroll_x, ph_y))
        else:
            sel = self._selection_range()
            offset = 0
            for i, line_str in enumerate(lines):
                line_start = offset
                line_end = offset + len(line_str)
                y = inner.top - self.scroll_y + i * line_h
                if not self.multiline:
                    y = inner.centery - line_h // 2

                if sel is not None:
                    s_start = max(sel[0], line_start)
                    s_end = min(sel[1], line_end)
                    if s_start < s_end:
                        x1 = inner.left - self.scroll_x + self.font.size(line_str[: s_start - line_start])[0]
                        x2 = inner.left - self.scroll_x + self.font.size(line_str[: s_end - line_start])[0]
                        sel_surf = pygame.Surface((max(1, x2 - x1), line_h), pygame.SRCALPHA)
                        sel_surf.fill(self.selection_color)
                        screen.blit(sel_surf, (x1, y))

                line_surf = self._render_line(line_str, fg_color)
                screen.blit(line_surf, (inner.left - self.scroll_x, y))
                offset = line_end + 1

        if self.focused and self.enabled and not self.readonly and self._cursor_visible:
            line_idx, col_idx = self._index_to_line_col(self.cursor_pos)
            line_str = lines[line_idx] if line_idx < len(lines) else ""
            cx = inner.left - self.scroll_x + self.font.size(line_str[:col_idx])[0]
            cy = inner.top - self.scroll_y + line_idx * line_h if self.multiline else inner.centery - line_h // 2
            pygame.draw.line(screen, self.cursor_color, (cx, cy + 2), (cx, cy + line_h - 2), 2)

        screen.set_clip(prev_clip)

class Scrolling(_WidgetMixin):
    PARAM_DESCRIPTIONS = {
        "parent": "Cha (None nếu gốc). Con chỉ kế thừa size, location, visible.",
        "size": "(w, h, rw, rh): kích thước khung cuộn.",
        "location": "(x, y, rx, ry): tâm khung cuộn.",
        "visible": "Hiển thị riêng; hiệu lực = visible & cha.effective_visible.",
        "columns": "Số nhóm/mục trên 1 hàng (int >= 1, hoặc 'auto' tự tính theo item_width).",
        "item_size": "(w, h) mặc định cho nhóm/item khi reflow (None = giữ size riêng của widget).",
        "gap_x": "Khoảng cách ngang giữa các nhóm trong cùng 1 hàng (px).",
        "gap_y": "Khoảng cách dọc giữa các hàng (px).",
        "scroll_speed": "Tốc độ cuộn mỗi nấc con lăn (px).",
        "scroll_axis": "'vertical', 'horizontal' hoặc 'both'.",
        "show_scrollbar": "Hiển thị thanh cuộn (True/False).",
        "scrollbar_width": "Độ dày thanh cuộn (px).",
        "scrollbar_color": "Màu thanh cuộn (RGB/RGBA).",
        "scrollbar_track_color": "Màu rãnh thanh cuộn (RGB/RGBA).",
        "bg_color": "Màu nền RGB/RGBA; None nếu trong suốt.",
        "bg_image": "Ảnh nền khung cuộn.",
        "bg_image_fit": "'stretch' hoặc 'cover'.",
        "blur_strength": "Độ mờ nền xuyên thấu (>0 bật blur nhìn thấy phần tử bị che).",
        "blur_tint": "Màu kính phủ (RGBA) lên vùng nền đã mờ.",
        "blur_interval": "Chu kỳ cập nhật blur (1 = mỗi frame).",
        "border_color": "Màu viền (None nếu không vẽ).",
        "border_width": "Độ dày viền (px).",
        "border_radius": "Bán kính bo góc (px).",
        "padding_x": "Đệm ngang bên trong khung cuộn (px).",
        "padding_y": "Đệm dọc bên trong khung cuộn (px).",
        "auto_reflow": "Tự xếp lại lưới khi thêm/xóa nhóm hoặc đổi kích thước.",
    }

    def __init__(
        self,
        parent=None,
        size=(520, 340, 1.0, 1.0),
        location=(None, None, 1.0, 1.0),
        visible=True,
        columns=2,
        item_size=None,
        gap_x=12,
        gap_y=12,
        scroll_speed=36,
        scroll_axis="vertical",
        show_scrollbar=True,
        scrollbar_width=8,
        scrollbar_color=(148, 163, 184, 210),
        scrollbar_track_color=(30, 41, 59, 120),
        bg_color=(15, 23, 42, 210),
        bg_image=None,
        bg_image_fit="stretch",
        blur_strength=0,
        blur_tint=(15, 23, 42, 130),
        blur_interval=1,
        border_color=(71, 85, 105),
        border_width=1,
        border_radius=12,
        padding_x=14,
        padding_y=14,
        auto_reflow=True,
    ):
        self.fixed_size = True
        self.widgets = []
        self.items = []  # Danh sách nhóm/widget theo thứ tự lưới

        self.columns = columns
        self.item_size = item_size
        self.gap_x = max(0, int(gap_x))
        self.gap_y = max(0, int(gap_y))
        self.scroll_speed = max(1, int(scroll_speed))
        self.scroll_axis = scroll_axis
        self.show_scrollbar = bool(show_scrollbar)
        self.scrollbar_width = max(4, int(scrollbar_width))
        self.scrollbar_color = scrollbar_color
        self.scrollbar_track_color = scrollbar_track_color

        self.bg_color = bg_color
        self.bg_image = bg_image
        self.bg_image_fit = bg_image_fit
        self.blur_strength = max(0, int(blur_strength))
        self.blur_tint = blur_tint
        self.blur_interval = max(1, int(blur_interval))
        self.border_color = border_color
        self.border_width = max(0, int(border_width))
        self.border_radius = max(0, int(border_radius))
        self.padding_x = max(0, int(padding_x))
        self.padding_y = max(0, int(padding_y))
        self.auto_reflow = bool(auto_reflow)

        self.scroll_x = 0.0
        self.scroll_y = 0.0
        self.content_width = 0
        self.content_height = 0
        self._base_positions = {}  # id(widget) -> (base_cx, base_cy)
        self._dragging_v = False
        self._dragging_h = False
        self._drag_offset = 0

        self._init_tree_state(parent, size, location, visible, default_rect_size=(520, 340))

    def _inner_rect(self):
        reserve_r = self.scrollbar_width + 4 if (self.show_scrollbar and self.scroll_axis in ("vertical", "both")) else 0
        reserve_b = self.scrollbar_width + 4 if (self.show_scrollbar and self.scroll_axis in ("horizontal", "both")) else 0
        w = max(1, self.rect.width - self.padding_x * 2 - reserve_r)
        h = max(1, self.rect.height - self.padding_y * 2 - reserve_b)
        return pygame.Rect(self.rect.x + self.padding_x, self.rect.y + self.padding_y, w, h)

    def _resolve_columns(self, inner_w, sample_w):
        if isinstance(self.columns, int) and self.columns >= 1:
            return self.columns
        step = max(1, sample_w + self.gap_x)
        return max(1, (inner_w + self.gap_x) // step)

    def set_columns(self, columns):
        self.columns = columns
        if self.auto_reflow:
            self.reflow()

    def add_group(self, widget, attach_parent=True):
        """Thêm 1 nhóm (thường là Frame chứa Label/Button/TextBox) hoặc widget vào lưới."""
        if widget not in self.items:
            self.items.append(widget)
        if widget not in self.widgets:
            self.widgets.append(widget)
        if attach_parent and hasattr(widget, "set_parent"):
            widget.set_parent(self, sync=False)
        if self.auto_reflow:
            self.reflow()
        return widget

    def add_widget(self, widget, attach_parent=True):
        return self.add_group(widget, attach_parent=attach_parent)

    def remove_group(self, widget):
        if widget in self.items:
            self.items.remove(widget)
        if widget in self.widgets:
            self.widgets.remove(widget)
        self._base_positions.pop(id(widget), None)
        if getattr(widget, "parent", None) is self and hasattr(widget, "set_parent"):
            widget.set_parent(None, sync=False)
        if self.auto_reflow:
            self.reflow()

    def remove_widget(self, widget):
        self.remove_group(widget)

    def reflow(self):
        """Xếp lại toàn bộ nhóm theo số cột/hàng và áp dụng độ cuộn hiện tại."""
        inner = self._inner_rect()
        visible_items = [w for w in self.items if getattr(w, "visible", True)]
        if not visible_items:
            self.content_width = inner.width
            self.content_height = inner.height
            self._base_positions.clear()
            return

        # Xác định kích thước từng nhóm
        sizes = []
        for w in visible_items:
            if self.item_size is not None:
                iw, ih = int(self.item_size[0]), int(self.item_size[1])
                if hasattr(w, "set_size"):
                    w.set_size((iw, ih, 1.0, 1.0), sync_children=True)
                else:
                    w.rect.size = (iw, ih)
            sizes.append(w.rect.size)

        sample_w = sizes[0][0] if sizes else 160
        cols = self._resolve_columns(inner.width, sample_w)
        rows = math.ceil(len(visible_items) / cols)

        row_heights = [0] * rows
        col_widths = [0] * cols
        for idx, (iw, ih) in enumerate(sizes):
            r = idx // cols
            c = idx % cols
            row_heights[r] = max(row_heights[r], ih)
            col_widths[c] = max(col_widths[c], iw)

        row_tops = []
        cur_y = 0
        for r, rh in enumerate(row_heights):
            row_tops.append(cur_y)
            cur_y += rh + (self.gap_y if r < rows - 1 else 0)

        col_lefts = []
        cur_x = 0
        for c, cw in enumerate(col_widths):
            col_lefts.append(cur_x)
            cur_x += cw + (self.gap_x if c < cols - 1 else 0)

        self.content_width = max(inner.width, cur_x)
        self.content_height = max(inner.height, cur_y)
        self._base_positions.clear()

        for idx, w in enumerate(visible_items):
            r = idx // cols
            c = idx % cols
            iw, ih = sizes[idx]
            base_cx = inner.left + col_lefts[c] + iw // 2
            base_cy = inner.top + row_tops[r] + ih // 2
            self._base_positions[id(w)] = (base_cx, base_cy)

        self._apply_scroll_offsets()

    def _clamp_scroll(self):
        inner = self._inner_rect()
        max_x = max(0.0, float(self.content_width - inner.width))
        max_y = max(0.0, float(self.content_height - inner.height))
        if self.scroll_axis == "vertical":
            self.scroll_x = 0.0
        elif self.scroll_axis == "horizontal":
            self.scroll_y = 0.0
        self.scroll_x = max(0.0, min(max_x, self.scroll_x))
        self.scroll_y = max(0.0, min(max_y, self.scroll_y))

    def _apply_scroll_offsets(self):
        self._clamp_scroll()
        dx = int(round(self.scroll_x))
        dy = int(round(self.scroll_y))
        for w in self.items:
            base = self._base_positions.get(id(w))
            if base is None:
                continue
            old_center = w.rect.center
            new_center = (base[0] - dx, base[1] - dy)
            if old_center != new_center:
                delta_x = new_center[0] - old_center[0]
                delta_y = new_center[1] - old_center[1]
                w.rect.center = new_center
                self._shift_descendants(w, delta_x, delta_y)

    def _shift_descendants(self, widget, dx, dy):
        for child in getattr(widget, "children", []):
            child.rect.move_ip(dx, dy)
            self._shift_descendants(child, dx, dy)

    def scroll_by(self, dx=0, dy=0):
        self.scroll_x += dx
        self.scroll_y += dy
        self._apply_scroll_offsets()

    def scroll_to_top(self):
        self.scroll_x = 0.0
        self.scroll_y = 0.0
        self._apply_scroll_offsets()

    def sync_from_parent(self, recursive=True):
        super().sync_from_parent(recursive=False)
        if self.auto_reflow:
            self.reflow()
        if recursive:
            for child in self.children:
                if child not in self.items and hasattr(child, "sync_from_parent"):
                    child.sync_from_parent(recursive=True)

    def _scrollbar_rects(self):
        inner = self._inner_rect()
        v_track = v_thumb = h_track = h_thumb = None

        if self.show_scrollbar and self.scroll_axis in ("vertical", "both") and self.content_height > inner.height:
            v_track = pygame.Rect(self.rect.right - self.scrollbar_width - 2, inner.top, self.scrollbar_width, inner.height)
            ratio = inner.height / self.content_height
            thumb_h = max(24, int(v_track.height * ratio))
            max_scroll = max(1.0, self.content_height - inner.height)
            thumb_y = v_track.top + int((v_track.height - thumb_h) * (self.scroll_y / max_scroll))
            v_thumb = pygame.Rect(v_track.x, thumb_y, v_track.width, thumb_h)

        if self.show_scrollbar and self.scroll_axis in ("horizontal", "both") and self.content_width > inner.width:
            h_track = pygame.Rect(inner.left, self.rect.bottom - self.scrollbar_width - 2, inner.width, self.scrollbar_width)
            ratio = inner.width / self.content_width
            thumb_w = max(24, int(h_track.width * ratio))
            max_scroll = max(1.0, self.content_width - inner.width)
            thumb_x = h_track.left + int((h_track.width - thumb_w) * (self.scroll_x / max_scroll))
            h_thumb = pygame.Rect(thumb_x, h_track.y, thumb_w, h_track.height)

        return v_track, v_thumb, h_track, h_thumb

    def _offset_event(self, event, pos_transform=None):
        if not hasattr(event, "pos"):
            return event
        pos = pos_transform(event.pos) if callable(pos_transform) else event.pos
        # Chuyển tọa độ cho widget con nếu cần (giữ nguyên hệ tọa độ màn hình vì widget đang dùng rect toàn cục)
        return event, pos

    def handle_event(self, event, pos_transform=None):
        if not self.effective_visible:
            return False

        if event.type == pygame.WINDOWLEAVE:
            self._dragging_v = False
            self._dragging_h = False
            for w in self.widgets:
                if hasattr(w, "reset_interaction"):
                    w.reset_interaction()
            return False

        pos = (
            pos_transform(event.pos)
            if (callable(pos_transform) and hasattr(event, "pos"))
            else getattr(event, "pos", None)
        )

        v_track, v_thumb, h_track, h_thumb = self._scrollbar_rects()

        if event.type == pygame.MOUSEWHEEL:
            mouse_pos = pos_transform(pygame.mouse.get_pos()) if callable(pos_transform) else pygame.mouse.get_pos()
            if self.rect.collidepoint(mouse_pos):
                mods = pygame.key.get_mods()
                shift = bool(mods & pygame.KMOD_SHIFT)
                if self.scroll_axis == "horizontal" or (self.scroll_axis == "both" and shift):
                    self.scroll_by(-event.y * self.scroll_speed, 0)
                else:
                    self.scroll_by(0, -event.y * self.scroll_speed)
                return True

        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1 and pos is not None:
            if v_thumb and v_thumb.collidepoint(pos):
                self._dragging_v = True
                self._drag_offset = pos[1] - v_thumb.y
                return True
            if v_track and v_track.collidepoint(pos):
                inner = self._inner_rect()
                ratio = (pos[1] - v_track.top) / max(1, v_track.height)
                self.scroll_y = ratio * max(0.0, self.content_height - inner.height)
                self._apply_scroll_offsets()
                return True
            if h_thumb and h_thumb.collidepoint(pos):
                self._dragging_h = True
                self._drag_offset = pos[0] - h_thumb.x
                return True
            if h_track and h_track.collidepoint(pos):
                inner = self._inner_rect()
                ratio = (pos[0] - h_track.left) / max(1, h_track.width)
                self.scroll_x = ratio * max(0.0, self.content_width - inner.width)
                self._apply_scroll_offsets()
                return True

        elif event.type == pygame.MOUSEMOTION and pos is not None:
            if self._dragging_v and v_track:
                inner = self._inner_rect()
                thumb_h = v_thumb.height if v_thumb else 24
                travel = max(1, v_track.height - thumb_h)
                ratio = (pos[1] - self._drag_offset - v_track.top) / travel
                self.scroll_y = ratio * max(0.0, self.content_height - inner.height)
                self._apply_scroll_offsets()
                return True
            if self._dragging_h and h_track:
                inner = self._inner_rect()
                thumb_w = h_thumb.width if h_thumb else 24
                travel = max(1, h_track.width - thumb_w)
                ratio = (pos[0] - self._drag_offset - h_track.left) / travel
                self.scroll_x = ratio * max(0.0, self.content_width - inner.width)
                self._apply_scroll_offsets()
                return True

        elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
            if self._dragging_v or self._dragging_h:
                self._dragging_v = False
                self._dragging_h = False
                return True

        if pos is not None and event.type in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP):
            if not self._inner_rect().collidepoint(pos):
                return False

        for w in reversed(self.widgets):
            if hasattr(w, "handle_event"):
                if w.handle_event(event, pos_transform=pos_transform):
                    return True
        return False

    def update(self, dt):
        if not self.effective_visible:
            return
        for w in self.widgets:
            if hasattr(w, "update"):
                w.update(dt)

    def draw(self, screen):
        if not self.effective_visible:
            return

        radius = min(self.border_radius, min(self.rect.width, self.rect.height) // 2)
        self._draw_backdrop(screen, self.rect, radius, bg_src=self.bg_image, fill_color=self.bg_color)

        if self.border_color and self.border_width > 0:
            pygame.draw.rect(screen, self.border_color, self.rect, width=self.border_width, border_radius=radius)

        inner = self._inner_rect()
        prev_clip = screen.get_clip()
        screen.set_clip(inner.clip(prev_clip))

        for w in self.items:
            if getattr(w, "effective_visible", getattr(w, "visible", True)) and w.rect.colliderect(inner):
                if hasattr(w, "draw"):
                    w.draw(screen)

        screen.set_clip(prev_clip)

        v_track, v_thumb, h_track, h_thumb = self._scrollbar_rects()
        for track, thumb in ((v_track, v_thumb), (h_track, h_thumb)):
            if track and thumb:
                t_surf = pygame.Surface(track.size, pygame.SRCALPHA)
                t_surf.fill(self.scrollbar_track_color)
                screen.blit(t_surf, track.topleft)
                b_surf = pygame.Surface(thumb.size, pygame.SRCALPHA)
                pygame.draw.rect(b_surf, self.scrollbar_color, (0, 0, thumb.width, thumb.height), border_radius=thumb.width // 2)
                screen.blit(b_surf, thumb.topleft)
