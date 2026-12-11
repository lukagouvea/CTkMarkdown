"""
Tkinter component for Markdown rendering.
Uses ctk.CTkTextbox with custom tags for better control and rendering.
"""

import tkinter as tk
import tkinter.font as tkfont
import customtkinter as ctk
import re
import webbrowser
import io
import urllib.request
from PIL import Image
from typing import Optional, Union, List, Callable


class CTkMarkdown(ctk.CTkTextbox):
    """CTkTextbox widget with Markdown rendering."""

    PYTHON_KEYWORDS = {
        'False', 'None', 'True', 'and', 'as', 'assert', 'async', 'await',
        'break', 'class', 'continue', 'def', 'del', 'elif', 'else', 'except',
        'finally', 'for', 'from', 'global', 'if', 'import', 'in', 'is',
        'lambda', 'nonlocal', 'not', 'or', 'pass', 'raise', 'return', 'try',
        'while', 'with', 'yield', 'print', 'len', 'range', 'str', 'int',
        'float', 'list', 'dict', 'set', 'tuple', 'open', 'input', 'type'
    }

    JS_KEYWORDS = {
        'async', 'await', 'break', 'case', 'catch', 'class', 'const', 'continue',
        'debugger', 'default', 'delete', 'do', 'else', 'export', 'extends',
        'finally', 'for', 'function', 'if', 'import', 'in', 'instanceof',
        'let', 'new', 'return', 'static', 'super', 'switch', 'this', 'throw',
        'try', 'typeof', 'var', 'void', 'while', 'with', 'yield', 'console',
        'log', 'true', 'false', 'null', 'undefined'
    }

    def __init__(self, master, markdown_text="", 
                 fonts:Union[dict[str, str],str,None]=None, 
                 type_scale:Optional[dict[str,float]]=None,
                 **kwargs):
        """Construct a Markdown widget.

        See customtkinterr.CTkTextbox for all inherited options

        Args: 
            master: widget parent
            markdown_text: markdown content to initialize with
            fonts: fonts to use for element types other than body text; 
                a `dict` with valid keys of 
                {'header', 'quote', 'list', 'table', 'core'},
                where the values are the font names,
                or a single `str` of a font name
                if that font should apply to everything.
                By default, the following is used:
                {        
                    'header': 'Segoe UI',
                    'quote': 'Segoe UI',
                    'list': 'Segoe UI',
                    'table': 'Consolas',
                    'code': 'Consolas',
                }
            type_scale: relative scale of elements to the body text;
                a `dict` where the values are the element tags,
                and the values are the relative scale ratio.
                By defaut, the following is used:
                {        
                    'h1': 1 + 12/15,
                    'h2': 1 + 8/15,
                    'h3': 1 + 5/15,
                    'h4': 1 + 3/15,
                    'h5': 1 + 2/15,
                    'h6': 1 + 1/15,
                    'code_inline': 1,
                    'code_block': 1,
                    'code_ui': 9/15, # lang_label & copy_btn
                    'blockquote': 1,
                    'list_number': 1, 
                    'table_header': 10/15,
                    'table_cell': 10/15,
                }

        Note: this widget inherits the `font` option from ctk (and tk)
            and uses it for the body text font and overall size scaling
        """

        defaults = {
            "cursor": "arrow",
            "wrap": "word"
        }
        if 'bg' in kwargs: kwargs['fg_color'] = kwargs.pop('bg')
        if 'fg' in kwargs: kwargs['text_color'] = kwargs.pop('fg')
        if 'borderwidth' in kwargs: kwargs['border_width'] = kwargs.pop('borderwidth')
        if 'relief' in kwargs: kwargs.pop('relief')
        if 'yscrollcommand' in kwargs: kwargs.pop('yscrollcommand')
        defaults.update(kwargs)
        super().__init__(master, **defaults)

        # --- Estado de links e âncoras (reiniciado a cada render) ---
        self._link_counter = 0      # contador para gerar tags únicas por link
        self._link_tags: list[str] = []  # nomes das tags de link criadas
        self._anchors: dict[str, str] = {}  # slug → nome do mark no textbox
        self._images: list[ctk.CTkImage]

        # --- font ---
        self._fonts = {        
            'header': 'Segoe UI',
            'quote': 'Segoe UI',
            'list': 'Segoe UI',
            'table': tkfont.Font(font=self._textbox.cget('font')).cget('family'),
            'code': 'Consolas',
        }
        if (isinstance(fonts,str)):
            self._fonts = {key: fonts 
                           for key in self._fonts.keys()}
        elif (isinstance(fonts,dict)):
            self._fonts = {key: (fonts[key] if (isinstance(fonts.get(key),str)) else value) 
                           for key, value in self._fonts.items()}
        else: 
            # silent default case
            pass

        # --- type scale ---
        self._base_font_size = 15 # 15 according to emperical testing
        self._type_scale = {        
            'h1': 1 + 12/15,
            'h2': 1 + 8/15,
            'h3': 1 + 5/15,
            'h4': 1 + 3/15,
            'h5': 1 + 2/15,
            'h6': 1 + 1/15,
            'code_inline': 1,
            'code_block': 1,
            'code_ui': 9/15, # lang_label & copy_btn
            'blockquote': 1,
            'list_number': 1, 
            'table_header': 1,
            'table_cell': 1,
        }
        def is_valid_type_scale(x):
            try:
                return float(x) >= 0
            except (TypeError, ValueError):
                return False
        if (isinstance(type_scale,dict)):
            self._type_scale = {key: (type_scale[key] if (is_valid_type_scale(type_scale.get(key))) else value) 
                           for key, value in self._type_scale.items()}
        else: 
            # silent default case
            pass

        # --- callbacks ---
        # keep track of callabled added inside the markdown content
        # so that when the content gets updated, they can be freed accordingly

        # Note: (1) These styling callbacks are needed because some tk elements are
        # used instead of ctk, so CTkAppearanceModeBaseClass and CTkScalingBaseClass
        # which handles these aspects are missing. These classes are also not exposed,
        # so the only solutions are to handle them here or switch to using ctk elements instead.
        
        # Note: (2) ctk.ScalingTracker is a bit finicky so scale changes are managed 
        # directly in _set_scaling
        
        # Currently, the tk + custom hander version is actually more consistent
        # why? because ctk.CTkScalingBaseClass does not deal with ipadx and ipady,
        # and table uses two layers of padding, one (in init) for label, 
        # another (in grid) for the borders
        self._use_tk = True

        self._appearance_callbacks: List[Callable] = []
        self._scaling_callbacks: List[Callable] = []

        self._setup_tags()
        try:
            ctk.AppearanceModeTracker.add(self._apply_theme, self)
        except Exception:
            pass
        self._render_markdown(markdown_text)

    # ──────────────────────────────────────────────
    #  Configuração de tags
    # ──────────────────────────────────────────────

    def _scale_tag(self,ratio:float=1):
        """Scale the tag font based on type scale ratio

        tkinter only accepts interger size in pt,
        so the output here has to be rounded.
        """
        return round(self._base_font_size * ratio)


    def _setup_tags(self):
        """Configure formatting tags."""
        base_font = tkfont.Font(font=self._textbox.cget('font'))
        base_size = int(base_font.cget('size'))
        base_family = base_font.cget('family')
        
        self._base_font_size = base_size

        header_family = self._fonts['header']
        quote_family = self._fonts['quote']
        list_family = self._fonts['list']
        table_family = self._fonts['table']
        code_family = self._fonts['code']

        self._theme_colors = {
            'light': {
                'heading_1': '#1a1a2e', 'heading_2': '#16213e', 'heading_3': '#1f4068',
                'heading_4': '#1b1b2f', 'heading_5': '#464866', 'heading_6': '#6b778d',
                'muted': '#6c757d', 'link': '#0d6efd',
                'code_inline_fg': '#d63384', 'code_inline_bg': '#f6f8fa',
                'code_block_fg': '#1f2328', 'code_block_bg': '#EEEEEE',
                'code_keyword': '#0550ae', 'code_string': '#0a3069',
                'code_comment': '#6e7781', 'code_number': '#953800',
                'code_function': '#8250df', 'code_class': '#1f6feb',
                'code_decorator': '#a371f7', 'code_operator': '#24292f',
                'blockquote_fg': '#6c757d', 'blockquote_bg': '#f8f9fa',
                'list_bullet': '#6c757d', 'list_number': '#0d6efd',
                'hr': '#dee2e6',
                'table_border': '#dee2e6',
                'table_header_bg': '#e9ecef', 'table_header_fg': '#212529',
                'table_cell_bg': '#ffffff', 'table_cell_fg': '#212529',
                'table_row_alt_bg': '#f8f9fa',
                'checkbox_done': '#198754', 'checkbox_pending': '#dc3545',
                'copy_btn_bg': '#e9ecef', 'copy_btn_fg': '#495057',
                'copy_btn_active_bg': '#198754', 'copy_btn_active_fg': '#ffffff',
            },
            'dark': {
                'heading_1': '#e6edf3', 'heading_2': '#d1d9e0', 'heading_3': '#b6c2cf',
                'heading_4': '#9fb0c2', 'heading_5': '#8b9bb0', 'heading_6': '#778899',
                'muted': '#9aa0a6', 'link': '#4da3ff',
                'code_inline_fg': '#ff7aa8', 'code_inline_bg': '#2b2b2b',
                'code_block_fg': '#f0f6fc', 'code_block_bg': '#212121',
                'code_keyword': '#569cd6', 'code_string': '#ce9178',
                'code_comment': '#6a9955', 'code_number': '#b5cea8',
                'code_function': '#dcdcaa', 'code_class': '#4ec9b0',
                'code_decorator': '#c586c0', 'code_operator': '#d4d4d4',
                'blockquote_fg': '#9aa0a6', 'blockquote_bg': '#20242a',
                'list_bullet': '#9aa0a6', 'list_number': '#4da3ff',
                'hr': '#30363d',
                'table_border': '#30363d',
                'table_header_bg': '#30363d', 'table_header_fg': '#e6edf3',
                'table_cell_bg': '#0d1117', 'table_cell_fg': '#c9d1d9',
                'table_row_alt_bg': '#161b22',
                'checkbox_done': '#3fb950', 'checkbox_pending': '#ff7b72',
                'copy_btn_bg': '#30363d', 'copy_btn_fg': '#8b949e',
                'copy_btn_active_bg': '#238636', 'copy_btn_active_fg': '#ffffff',
            }
        }

        self._textbox.tag_config('h1', font=(header_family, self._scale_tag(self._type_scale['h1']), 'bold'), spacing1=self._scale_tag(20/15), spacing3=self._scale_tag(10/15))
        self._textbox.tag_config('h2', font=(header_family, self._scale_tag(self._type_scale['h2']), 'bold'),  spacing1=self._scale_tag(18/15), spacing3=self._scale_tag(8/15))
        self._textbox.tag_config('h3', font=(header_family, self._scale_tag(self._type_scale['h3']), 'bold'),  spacing1=self._scale_tag(15/15), spacing3=self._scale_tag(6/15))
        self._textbox.tag_config('h4', font=(header_family, self._scale_tag(self._type_scale['h4']), 'bold'),  spacing1=self._scale_tag(12/15), spacing3=self._scale_tag(5/15))
        self._textbox.tag_config('h5', font=(header_family, self._scale_tag(self._type_scale['h5']), 'bold'),  spacing1=self._scale_tag(10/15), spacing3=self._scale_tag(4/15))
        self._textbox.tag_config('h6', font=(header_family, self._scale_tag(self._type_scale['h6']), 'bold'),  spacing1=self._scale_tag(8/15),  spacing3=self._scale_tag(3/15))

        self._textbox.tag_config('bold',        font=(base_family, self._scale_tag(1), 'bold'))
        self._textbox.tag_config('italic',      font=(base_family, self._scale_tag(1), 'italic'))
        self._textbox.tag_config('bold_italic', font=(base_family, self._scale_tag(1), 'bold italic'))
        self._textbox.tag_config('strikethrough', overstrike=True)
        self._textbox.tag_config('underline',   underline=True)

        self._textbox.tag_config('code_inline', font=(code_family, self._scale_tag(self._type_scale['code_inline'])), spacing1=self._scale_tag(2/15))
        self._textbox.tag_config('code_block',  font=(code_family, self._scale_tag(self._type_scale['code_block'])),
                                 spacing1=self._scale_tag(10/15), spacing3=self._scale_tag(10/15), 
                                 lmargin1=self._scale_tag(20/15), lmargin2=self._scale_tag(20/15), rmargin=self._scale_tag(20/15))

        for tag in ('code_keyword', 'code_string', 'code_comment', 'code_number',
                    'code_function', 'code_class', 'code_decorator', 'code_operator'):
            self._textbox.tag_config(tag, font=(code_family, self._scale_tag(1 - 1/15)))

        self._textbox.tag_config('blockquote', font=(quote_family, self._scale_tag(self._type_scale['blockquote']), 'italic'),
                                 lmargin1=self._scale_tag(30/15), lmargin2=self._scale_tag(30/15), spacing1=self._scale_tag(8/15), spacing3=self._scale_tag(8/15), borderwidth=self._scale_tag(3/15))

        # Tag genérica de link (visual); cada link terá também uma tag única para binding)
        self._textbox.tag_config('link', underline=True)
        # Cursor é gerenciado por tag, então não vinculamos aqui ao 'link' genérico

        self._textbox.tag_config('list_item',   lmargin1=self._scale_tag(25/15), lmargin2=self._scale_tag(40/15))
        self._textbox.tag_config('list_bullet')
        self._textbox.tag_config('list_number', font=(list_family, self._scale_tag(self._type_scale['list_number']), 'bold'))

        self._textbox.tag_config('hr', font=(list_family, self._scale_tag(4/15)), spacing1=self._scale_tag(15/15), spacing3=self._scale_tag(15/15), justify='center')

        self._textbox.tag_config('table_border', font=(table_family, self._scale_tag(1)))
        self._textbox.tag_config('table_header', font=(table_family, self._scale_tag(1), 'bold'))
        self._textbox.tag_config('table_cell',   font=(table_family, self._scale_tag(1)))
        self._textbox.tag_config('table_row_alt', font=(table_family, self._scale_tag(1)))

        self._textbox.tag_config('checkbox_done')
        self._textbox.tag_config('checkbox_pending')

        self._apply_theme()

        # Mantém a seleção acima das tags com background próprio (código, citação...),
        # senão o destaque da seleção fica invisível nelas
        self._textbox.tag_raise('sel')

    def _get_mode(self, mode=None):
        if mode is None:
            mode = ctk.get_appearance_mode()
        return 'dark' if str(mode).lower().startswith('dark') else 'light'

    def _apply_theme(self, mode=None):
        mode = self._get_mode(mode)
        c = self._theme_colors[mode]
        tb = self._textbox

        for level in range(1, 7):
            tb.tag_config(f'h{level}', foreground=c[f'heading_{level}'])

        tb.tag_config('strikethrough', foreground=c['muted'])
        tb.tag_config('code_inline',   foreground=c['code_inline_fg'], background=c['code_inline_bg'])
        tb.tag_config('code_block',    foreground=c['code_block_fg'],  background=c['code_block_bg'])

        for attr in ('code_keyword', 'code_string', 'code_comment', 'code_number',
                     'code_function', 'code_class', 'code_decorator', 'code_operator'):
            tb.tag_config(attr, foreground=c[attr])

        tb.tag_config('blockquote', foreground=c['blockquote_fg'], background=c['blockquote_bg'])
        tb.tag_config('link',       foreground=c['link'])

        tb.tag_config('list_bullet', foreground=c['list_bullet'])
        tb.tag_config('list_number', foreground=c['list_number'])
        tb.tag_config('hr',          foreground=c['hr'])

        tb.tag_config('table_border',   foreground=c['table_border'])
        tb.tag_config('table_header',   background=c['table_header_bg'], foreground=c['table_header_fg'])
        tb.tag_config('table_cell',     background=c['table_cell_bg'],   foreground=c['table_cell_fg'])
        tb.tag_config('table_row_alt',  background=c['table_row_alt_bg'], foreground=c['table_cell_fg'])

        tb.tag_config('checkbox_done',    foreground=c['checkbox_done'])
        tb.tag_config('checkbox_pending', foreground=c['checkbox_pending'])

        # Atualiza todas as tags de link individuais criadas neste render
        for tag in self._link_tags:
            tb.tag_config(tag, foreground=c['link'], underline=True)

    
    def _set_scaling(self, *args, **kwargs):
        super()._set_scaling(*args, **kwargs)
        # re-calculate scaling for all the tags
        self._setup_tags()
        # custom scaling functions for injected widgets
        for callback in self._scaling_callbacks:
            callback()

    # ──────────────────────────────────────────────
    #  API pública
    # ──────────────────────────────────────────────

    def set_markdown(self, markdown_text: str):
        """Re-renderiza o conteúdo Markdown."""
        self._render_markdown(markdown_text)

    # ──────────────────────────────────────────────
    #  Links e âncoras  ← NOVIDADE
    # ──────────────────────────────────────────────

    def _heading_slug(self, text: str) -> str:
        """
        Converte texto de um heading em um slug de âncora.
        Segue a mesma convenção do GitHub:
        - remove marcação inline
        - lowercase
        - remove caracteres especiais (não-word, não-espaço, não-hífen)
        - cada espaço → hífen individualmente (sem colapsar)

        Exemplo: "Seção A — Formatação"
          → remove '—'  → "seção a  formatação"  (dois espaços)
          → replace ' ' → "seção-a--formatação"   (dois hífens, correto)
        """
        text = re.sub(r'[*_`~#\[\]]', '', text)
        text = text.lower().strip()
        text = re.sub(r'[^\w\s-]', '', text)
        text = text.replace(' ', '-')   # substitui espaço a espaço, sem colapsar
        return text

    def _insert_link(self, text: str, url: str, base_tag: str | None = None,
                     styles: tuple[str, ...] = ()):
        """
        Insere texto de link com uma tag única para binding de evento.
        - URLs externas (http/https): abre no navegador.
        - URLs internas (#ancora): faz scroll para o heading correspondente.
        """
        tag_name = f'_lnk_{self._link_counter}'
        self._link_counter += 1
        self._link_tags.append(tag_name)

        # Estilo visual herdado da tag genérica 'link'
        mode = self._get_mode()
        color = self._theme_colors[mode]['link']
        self._textbox.tag_config(tag_name, foreground=color, underline=True)

        # Bindings de evento
        self._textbox.tag_bind(
            tag_name, '<Button-1>',
            lambda e, u=url: self._handle_link_click(u)
        )
        self._textbox.tag_bind(
            tag_name, '<Enter>',
            lambda e: self.configure(cursor='hand2')
        )
        self._textbox.tag_bind(
            tag_name, '<Leave>',
            lambda e: self.configure(cursor='arrow')
        )

        self._insert_formatted_text(text, base_tag, styles + (tag_name,))

    def _handle_link_click(self, url: str):
        """Trata clique em link: externo abre navegador, interno faz scroll."""
        if url.startswith('#'):
            slug = url[1:]
            mark = self._anchors.get(slug)

            if not mark:
                # Fallback: tenta normalizar espaços e caixa
                slug_normalized = slug.replace(' ', '-').lower()
                mark = self._anchors.get(slug_normalized)

            if mark:
                try:
                    # Resolve o mark para um índice linha.coluna explícito
                    # antes de chamar see(), evitando ambiguidade no CTkTextbox
                    index = self._textbox.index(mark)
                    self._textbox.see(index)
                    # Força o CTkTextbox a propagar a nova posição de scroll
                    # para seu próprio frame e scrollbar
                    self._textbox.update_idletasks()
                except tk.TclError:
                    pass  # mark não existe mais (render foi resetado)
        else:
            webbrowser.open(url)

    def _register_heading_anchor(self, text: str):
        """
        Registra a posição atual como âncora nomeada para um heading.
        Deve ser chamado ANTES de inserir o texto do heading.

        Usa nomes de mark numéricos (_anc_0, _anc_1, …) para evitar
        problemas com caracteres Unicode em nomes de mark do Tkinter.
        """
        slug = self._heading_slug(text)

        # Garante slug único com sufixo numérico se necessário
        original_slug = slug
        suffix = 1
        while slug in self._anchors:
            slug = f'{original_slug}-{suffix}'
            suffix += 1

        # Nome do mark: índice numérico seguro para o Tkinter
        mark_name = f'_anc_{len(self._anchors)}'

        # Pega o índice exato atual antes da inserção
        current_index = self._textbox.index("end-1c")

        # gravity='left' → o mark não avança quando texto é inserido nessa posição,
        # ficando exatamente no início do heading
        self._textbox.mark_set(mark_name, current_index)
        self._textbox.mark_gravity(mark_name, 'left')

        self._anchors[slug] = mark_name

    def _insert_image(self, alt_text: str, url: str):
        """Insere uma imagem no texto, baixando-a se for uma URL."""
        try:
            if url.startswith('http://') or url.startswith('https://'):
                req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
                with urllib.request.urlopen(req) as response:
                    image_data = response.read()
                img = Image.open(io.BytesIO(image_data))
            else:
                img = Image.open(url)

            # Redimensiona mantendo a proporção para caber bem, opcionalmente
            max_width = 800
            max_height = 600
            if img.width > max_width or img.height > max_height:
                img.thumbnail((max_width, max_height), Image.Resampling.LANCZOS)
            
            ctk_img = ctk.CTkImage(light_image=img, dark_image=img, size=(img.width, img.height))
            self._images.append(ctk_img)  # Mantém referência para evitar GC
            
            img_label = ctk.CTkLabel(self, text="", image=ctk_img)
            self._textbox.window_create(tk.END, window=img_label)
        except Exception as e:
            # Em caso de erro, apenas mostra o alt text como fallback ou um marcador de erro
            self.insert(tk.END, f"🖼️ [{alt_text}]", "italic")

    # ──────────────────────────────────────────────
    #  Renderização principal
    # ──────────────────────────────────────────────

    _SETEXT_UNDERLINE = re.compile(r'^ {0,3}(=+|-+)\s*$')

    @staticmethod
    def _is_container_line(line: str) -> bool:
        """Indica se a linha é de citação ou item de lista."""
        return (line.strip().startswith('>')
                or re.match(r'^\s*([-*+]|\d+\.)\s+.+$', line) is not None)

    @classmethod
    def _is_table_start(cls, lines: list[str], i: int) -> bool:
        """Indica se uma tabela começa na linha i (cabeçalho seguido do separador)."""
        return ('|' in lines[i] and i + 1 < len(lines)
                and re.match(r'^[\s|:-]+$', lines[i + 1]) is not None
                and not cls._SETEXT_UNDERLINE.match(lines[i + 1]))

    @classmethod
    def _is_paragraph_line(cls, lines: list[str], i: int) -> bool:
        """Indica se a linha i é texto comum, e não início de outro bloco."""
        line = lines[i]
        text = line.strip()
        return not (
            not text
            or text.startswith('```')
            or re.match(r'^(-{3,}|\*{3,}|_{3,})$', text)
            or re.match(r'^#{1,6}\s+.+$', text)
            or cls._is_container_line(line)
            or cls._is_table_start(lines, i)
        )

    def _insert_heading(self, content: str, level: int):
        """Insere um heading, registrando a âncora antes do texto."""
        self._register_heading_anchor(content)
        self._insert_formatted_text(content, f'h{level}')
        self.insert(tk.END, '\n')

    def _render_markdown(self, text: str):
        """Processa e renderiza Markdown."""
        # Reinicia estado de links/âncoras a cada render
        self._link_counter = 0
        self._link_tags = []
        self._anchors = {}
        self._images = []  # Evita garbage collection das imagens

        self.configure(state='normal')

        # Destrói os widgets embutidos pelo tkinter antes de apagar o texto. Se só o
        # Tk os apagasse, o CTkLabel das imagens seguiria registrado no customtkinter
        # e set_widget_scaling() quebraria ao tentar redimensioná-lo
        for name in self._textbox.window_names():
            self._textbox.nametowidget(name).destroy()
        self.delete("0.0", "end")

        # since we delete all content, 
        # simply remove all callbacks created in the content
        # for callback in self._scaling_callbacks:
            # ctk.ScalingTracker.remove_widget(callback,self)
        self._scaling_callbacks.clear()
        for callback in self._appearance_callbacks:
            ctk.AppearanceModeTracker.remove(callback)
        self._appearance_callbacks.clear()

        lines = text.split('\n')
        i = 0
        in_code_block = False
        code_block_content: list[str] = []
        code_language = ""
        paragraph_end = 0  # até esta linha, o parágrafo atual já foi verificado

        while i < len(lines):
            line = lines[i]

            # Bloco de código
            if line.strip().startswith('```'):
                if not in_code_block:
                    in_code_block = True
                    code_language = line.strip()[3:].strip().lower()
                    code_block_content = []
                else:
                    in_code_block = False
                    self._insert_code_block('\n'.join(code_block_content), code_language)
                    code_block_content = []
                    code_language = ""
                i += 1
                continue

            if in_code_block:
                code_block_content.append(line)
                i += 1
                continue

            # Linha horizontal
            if re.match(r'^(-{3,}|\*{3,}|_{3,})\s*$', line.strip()):
                self.insert(tk.END, '─' * 60 + '\n', 'hr')
                i += 1
                continue

            # Headings
            header_match = re.match(r'^\s*(#{1,6})\s+(.+)$', line)
            if header_match:
                level = len(header_match.group(1))
                content = header_match.group(2)
                self._insert_heading(content, level)
                i += 1
                continue

            # Blockquote
            if line.strip().startswith('>'):
                quote_lines = []
                while i < len(lines) and lines[i].strip().startswith('>'):
                    quote_lines.append(lines[i].strip()[1:].strip())
                    i += 1
                quote_text = ' '.join(quote_lines)
                self.insert(tk.END, '┃ ', 'blockquote')
                self._insert_formatted_text(quote_text + '      ', 'blockquote')
                self.insert(tk.END, '\n\n')
                continue

            # Lista não-ordenada
            list_match = re.match(r'^(\s*)([-*+])\s+(.+)$', line)
            if list_match:
                indent = len(list_match.group(1)) // 2
                content = list_match.group(3)
                checkbox_match = re.match(r'\[([ xX])\]\s*(.+)', content)
                if checkbox_match:
                    checked = checkbox_match.group(1).lower() == 'x'
                    text_content = checkbox_match.group(2)
                    checkbox = '☑' if checked else '☐'
                    tag = 'checkbox_done' if checked else 'checkbox_pending'
                    self.insert(tk.END, '  ' * indent + checkbox + ' ', tag)
                    self._insert_formatted_text(text_content, 'list_item')
                else:
                    self.insert(tk.END, '  ' * indent + '• ', 'list_bullet')
                    self._insert_formatted_text(content, 'list_item')
                self.insert(tk.END, '\n')
                i += 1
                continue

            # Lista ordenada
            ordered_match = re.match(r'^(\s*)(\d+)\.\s+(.+)$', line)
            if ordered_match:
                indent = len(ordered_match.group(1)) // 2
                num = ordered_match.group(2)
                content = ordered_match.group(3)
                self.insert(tk.END, '  ' * indent + f'{num}. ', 'list_number')
                self._insert_formatted_text(content, 'list_item')
                self.insert(tk.END, '\n')
                i += 1
                continue

            # Heading setext: parágrafo sublinhado com === (h1) ou --- (h2)
            if i >= paragraph_end and self._is_paragraph_line(lines, i):
                # Texto logo após lista/citação ainda pertence a ela; aí o --- é só uma linha
                after_container = i > 0 and self._is_container_line(lines[i - 1])
                paragraph_end = i + 1
                while (paragraph_end < len(lines)
                       and not self._SETEXT_UNDERLINE.match(lines[paragraph_end])
                       and self._is_paragraph_line(lines, paragraph_end)):
                    paragraph_end += 1
                underline = (self._SETEXT_UNDERLINE.match(lines[paragraph_end])
                             if paragraph_end < len(lines) else None)
                if underline and not after_container:
                    level = 1 if underline.group(1)[0] == '=' else 2
                    content = ' '.join(l.strip() for l in lines[i:paragraph_end])
                    self._insert_heading(content, level)
                    i = paragraph_end + 1
                    paragraph_end = i
                    continue

            # Tabela
            if self._is_table_start(lines, i):
                table_lines = []
                while i < len(lines) and '|' in lines[i]:
                    table_lines.append(lines[i])
                    i += 1
                self._insert_table(table_lines)
                continue

            # Parágrafo normal
            if line.strip():
                self._insert_formatted_text(line)
                self.insert(tk.END, '\n')
            else:
                self.insert(tk.END, '\n')

            i += 1

        self.configure(state='disabled')

    # ──────────────────────────────────────────────
    #  Formatação inline
    # ──────────────────────────────────────────────

    # Um caractere de conteúdo; trechos de `código` contam como uma unidade,
    # para que os delimitadores dentro deles sejam ignorados
    _INLINE_CHAR = r'(?:`[^`]+`|`(?![^`]+`)|[^`])'

    # '_' só delimita nas bordas de palavras (snake_case fica intacto)
    _INLINE_PATTERN = re.compile(
        rf'(?P<bold_italic>\*\*\*(?P<bi_text>{_INLINE_CHAR}+?)\*\*\*'
        rf'|(?<!\w)___(?P<bi_text2>{_INLINE_CHAR}+?)___(?!\w))'
        # (?!\*(?!\*)): em '**a *b***', o primeiro '*' do final fecha o itálico
        rf'|(?P<bold>\*\*(?P<b_text>{_INLINE_CHAR}+?)\*\*(?!\*(?!\*))'
        rf'|(?<!\w)__(?P<b_text2>{_INLINE_CHAR}+?)__(?!\w))'
        # o itálico pode conter **negrito**
        r'|(?P<italic>\*(?![\s*])(?P<i_text>(?:\*\*[^*]+\*\*|`[^`]+`|`(?![^`]+`)|[^*`])+?)(?<!\s)\*'
        rf'|(?<!\w)_(?![\s_])(?P<i_text2>{_INLINE_CHAR}+?)(?<!\s)_(?!\w))'
        rf'|(?P<strike>~~(?P<s_text>{_INLINE_CHAR}+?)~~)'
        r'|(?P<code>`(?P<c_text>[^`]+)`)'
        r'|(?P<image>!\[(?P<img_alt>[^\]]*)\]\((?P<img_url>[^)]+)\))'
        r'|(?P<link>\[(?P<l_text>[^\]]+)\]\((?P<l_url>[^)]+)\))'
    )

    # (grupo, tag, grupos com o conteúdo)
    _INLINE_STYLES = (
        ('bold_italic', 'bold_italic', ('bi_text', 'bi_text2')),
        ('bold', 'bold', ('b_text', 'b_text2')),
        ('italic', 'italic', ('i_text', 'i_text2')),
        ('strike', 'strikethrough', ('s_text',)),
    )

    @staticmethod
    def _add_style(styles: tuple[str, ...], tag: str) -> tuple[str, ...]:
        """Acrescenta um estilo aos já ativos."""
        font_tags = ('bold', 'italic', 'bold_italic')
        if tag in font_tags:
            # O Tk só aplica a fonte de uma tag, então negrito + itálico viram uma só
            for active in styles:
                if active in font_tags and active != tag:
                    return tuple('bold_italic' if t == active else t for t in styles)
        return styles if tag in styles else styles + (tag,)

    def _insert_formatted_text(self, text: str, base_tag: str | None = None,
                               styles: tuple[str, ...] = ()):
        """
        Insere texto com formatação inline (negrito, itálico, links, etc.).
        O conteúdo de cada formatação é interpretado recursivamente, com
        `styles` acumulando as tags ativas.
        """
        def put(content: str, active: tuple[str, ...]):
            tags = active + (base_tag,) if base_tag else active
            if tags:
                self.insert(tk.END, content, tags)
            else:
                self.insert(tk.END, content)

        last_end = 0
        for match in self._INLINE_PATTERN.finditer(text):
            start, end = match.span()
            if start > last_end:
                put(text[last_end:start], styles)

            if match.group('code'):
                put(match.group('c_text'), self._add_style(styles, 'code_inline'))
            elif match.group('image'):
                self._insert_image(match.group('img_alt'), match.group('img_url'))
            elif match.group('link'):
                # ← usa _insert_link em vez de tag genérica
                self._insert_link(
                    match.group('l_text'),
                    match.group('l_url'),
                    base_tag,
                    styles
                )
            else:
                for group, tag, content_groups in self._INLINE_STYLES:
                    if match.group(group):
                        content = next(match.group(g) for g in content_groups if match.group(g))
                        inner = self._add_style(styles, tag)
                        if inner != styles:
                            self._insert_formatted_text(content, base_tag, inner)
                        else:
                            # estilo já ativo: nada a acrescentar (e limita a recursão)
                            put(content, styles)
                        break

            last_end = end

        if last_end < len(text):
            put(text[last_end:], styles)

    # ──────────────────────────────────────────────
    #  Blocos de código com botão copiar  ← NOVIDADE
    # ──────────────────────────────────────────────

    def _insert_code_block(self, code: str, language: str):
        """Insere bloco de código com cabeçalho e botão Copiar."""
        self.insert(tk.END, '\n')

        mode = self._get_mode()
        c = self._theme_colors[mode]

        # Frame que contém label de linguagem + botão copiar
        header_frame = tk.Frame(self._textbox, bg=c['code_block_bg'])

        all_widgets: list[tuple[tk.Label, str]] = []

        if self._use_tk:
            lang_label = tk.Label(
                header_frame,
                text=language.upper() if language else 'CODE',
                font=(self._fonts['code'], self._scale_tag(self._type_scale['code_ui'])), # 9
                bg=c['code_block_bg'],
                fg=c['code_comment'],
                padx=self._scale_tag(10/15), pady=self._scale_tag(3/15), anchor='w'
            )
            lang_label.pack(side=tk.LEFT, fill=tk.X, expand=True)
        else:
            lang_label = ctk.CTkLabel(
                header_frame,
                text=language.upper() if language else 'CODE',
                font=(self._fonts['code'], self._scale_tag(self._type_scale['code_ui'])), # 9
                bg_color=c['code_block_bg'],
                fg_color=c['code_block_bg'],
                text_color=c['code_comment'],
                corner_radius=0,height=0
            )
            lang_label.pack(side=tk.LEFT, fill=tk.X, expand=True,
                            padx=self._scale_tag(10/15), pady=self._scale_tag(3/15), anchor='w')
        all_widgets.append((lang_label,'lbl'))

        def copy_to_clipboard(code_content=code):
            self.clipboard_clear()
            self.clipboard_append(code_content)
            tc = self._theme_colors[self._get_mode()]
            copy_btn.configure(text='✓', bg=tc['copy_btn_active_bg'], fg=tc['copy_btn_active_fg']) # Copiado!

            def restore_button():
                # o tema pode ter mudado ou o conteúdo sido re-renderizado nesse meio tempo
                if copy_btn.winfo_exists():
                    copy_btn.configure(text='⎘') # Copiar
                    update_code_theme()

            self.after(1500, restore_button)

        copy_btn = tk.Button(
            header_frame,
            text='⎘', # Copiar
            font=(self._fonts['table'], self._scale_tag(self._type_scale['code_ui'])), # 9
            bg=c['copy_btn_bg'],
            fg=c['copy_btn_fg'],
            activebackground=c['copy_btn_active_bg'],
            activeforeground=c['copy_btn_active_fg'],
            relief='flat',
            highlightthickness=0, # sem a borda nativa do Tk em volta do botão
            padx=self._scale_tag(8/15), pady=self._scale_tag(3/15),
            cursor='hand2',
            command=copy_to_clipboard
        )

        copy_btn.pack(side=tk.RIGHT, padx=6, pady=3)
        all_widgets.append((copy_btn,'btn'))

        self._textbox.window_create(tk.END, window=header_frame)
        self.insert(tk.END, '\n')

        # Destaque sintático
        if language in ('python', 'py'):
            self._highlight_python(code)
        elif language in ('javascript', 'js', 'typescript', 'ts'):
            self._highlight_javascript(code)
        else:
            self.insert(tk.END, code + '\n', 'code_block')

        self.insert(tk.END, '\n')

        # registra callback para atualização de tema
        def update_code_theme(new_mode=None, widgets=all_widgets, frame=header_frame):
            tc = self._theme_colors[self._get_mode(new_mode)]
            frame.configure(bg=tc['code_block_bg'])
            for widget, role in widgets:
                if role == 'btn':
                    widget.configure(bg=tc['copy_btn_bg'], fg=tc['copy_btn_fg'],
                                     activebackground=tc['copy_btn_active_bg'],
                                     activeforeground=tc['copy_btn_active_fg'])
                elif self._use_tk:
                    widget.configure(bg=tc['code_block_bg'], fg=tc['code_comment'])
                else:
                    widget.configure(bg_color=tc['code_block_bg'], fg_color=tc['code_block_bg'],
                                     text_color=tc['code_comment'])

        ctk.AppearanceModeTracker.add(update_code_theme, self)
        self._appearance_callbacks.append(update_code_theme)

        # registers callback for scale updates
        def update_code_scale(new_window_scale=None, new_widget_scale=None, widgets=all_widgets):
            # the scales are maintained internally
            for lbl, role in widgets:
                if role == 'lbl': # labels can be switched to ctk
                    if self._use_tk:
                        lbl.configure(font=(self._fonts['code'], self._scale_tag(self._type_scale['code_ui'])),
                                        padx=self._scale_tag(10/15),
                                        pady=self._scale_tag(3/15)
                                        )
                elif role == 'btn': # ctk.CTkButton is significantly different from tk.Button, 
                    # so instead of a direct refactor, we use this custom update code
                    lbl.configure(font=(self._fonts['table'], self._scale_tag(self._type_scale['code_ui'])),
                                  padx=self._scale_tag(8/15),
                                  pady=self._scale_tag(3/15)
                                  )

        try:
            # ctk.ScalingTracker.add_widget(update_code_scale, self)
            self._scaling_callbacks.append(update_code_scale)
        except Exception:
            pass

    # ──────────────────────────────────────────────
    #  Realce sintático
    # ──────────────────────────────────────────────

    def _highlight_python(self, code: str):
        patterns = [
            (r'#.*$', 'code_comment'),
            (r'("""[\s\S]*?"""|\'\'\'[\s\S]*?\'\'\')', 'code_string'),
            (r'(["\'])(?:(?!\1|\\).|\\.)*\1', 'code_string'),
            (r'\b(\d+\.?\d*)\b', 'code_number'),
            (r'@\w+', 'code_decorator'),
            (r'\bdef\s+(\w+)', 'code_function'),
            (r'\bclass\s+(\w+)', 'code_class'),
        ]
        for line in code.split('\n'):
            self._highlight_line(line, patterns, self.PYTHON_KEYWORDS)
            self.insert(tk.END, '\n', 'code_block')

    def _highlight_javascript(self, code: str):
        patterns = [
            (r'//.*$', 'code_comment'),
            (r'/\*[\s\S]*?\*/', 'code_comment'),
            (r'(["\'])(?:(?!\1|\\).|\\.)*\1', 'code_string'),
            (r'`[^`]*`', 'code_string'),
            (r'\b(\d+\.?\d*)\b', 'code_number'),
            (r'\bfunction\s+(\w+)', 'code_function'),
            (r'const\s+(\w+)\s*=\s*\([^)]*\)\s*=>', 'code_function'),
        ]
        for line in code.split('\n'):
            self._highlight_line(line, patterns, self.JS_KEYWORDS)
            self.insert(tk.END, '\n', 'code_block')

    def _highlight_line(self, line: str, patterns: list, keywords: set):
        if not line:
            return
        highlights = []
        for pattern, tag in patterns:
            for m in re.finditer(pattern, line, re.MULTILINE):
                highlights.append((m.start(), m.end(), tag))
        for keyword in keywords:
            for m in re.finditer(rf'\b{re.escape(keyword)}\b', line):
                highlights.append((m.start(), m.end(), 'code_keyword'))

        highlights.sort(key=lambda x: (x[0], -x[1]))
        filtered, last_end = [], 0
        for start, end, tag in highlights:
            if start >= last_end:
                filtered.append((start, end, tag))
                last_end = end

        last_pos = 0
        for start, end, tag in filtered:
            if start > last_pos:
                self.insert(tk.END, line[last_pos:start], 'code_block')
            self.insert(tk.END, line[start:end], ('code_block', tag))
            last_pos = end
        if last_pos < len(line):
            self.insert(tk.END, line[last_pos:], 'code_block')

    # ──────────────────────────────────────────────
    #  Tabelas com suporte a tema  ← NOVIDADE
    # ──────────────────────────────────────────────

    def _insert_table(self, table_lines: list):
        """Insere tabela responsiva ao tema claro/escuro."""
        if len(table_lines) < 2:
            return

        def table_text(text: str) -> str:
            return re.sub(r'<br\s*/?>', '\n', text, flags=re.IGNORECASE)
        
        header_line = table_lines[0].strip().strip('|')
        #headers = [c.strip() for c in header_line.split('|')]
        headers =  [table_text(c.strip()) for c in header_line.split('|')]

        rows = []
        for line in table_lines[2:]:
            line = line.strip().strip('|')
            cells = [c.strip() for c in line.split('|')]
            if cells and any(c for c in cells):
                rows.append(cells)

        mode = self._get_mode()
        c = self._theme_colors[mode]

        # O bg do frame age como cor de borda entre células
        table_frame = tk.Frame(self._textbox, bg=c['table_border'], padx=0, pady=0)

        # Trata o scroll do mouse para não travar sobre a tabela
        def forward_scroll(event):
            # Para Windows/Mac (event.delta) e Linux (event.num)
            if hasattr(event, "delta") and event.delta != 0:
                self._textbox.yview_scroll(int(-1 * (event.delta / 120)), "units")
            elif hasattr(event, "num"):
                if event.num == 5:
                    self._textbox.yview_scroll(1, "units")
                elif event.num == 4:
                    self._textbox.yview_scroll(-1, "units")

        table_frame.bind("<MouseWheel>", forward_scroll)
        table_frame.bind("<Button-4>", forward_scroll)
        table_frame.bind("<Button-5>", forward_scroll)

        # Referência para atualização de tema posterior
        all_widgets: list[tuple[tk.Label, str]] = []  # (label, role)
        
        for col, header in enumerate(headers):
            if self._use_tk:
                lbl = tk.Label(
                    table_frame, text=header,
                    font=(self._fonts['table'], self._scale_tag(self._type_scale['table_header']), 'bold'), # 10
                    bg=c['table_header_bg'], fg=c['table_header_fg'],
                    padx=self._scale_tag(10/15), pady=self._scale_tag(5/15), relief='flat', anchor='w'
                )
                lbl.grid(row=0, column=col, sticky='nsew', padx=1, pady=1)
            else: 
                lbl = ctk.CTkLabel(
                    table_frame, text=header,
                    font=(self._fonts['table'], self._scale_tag(self._type_scale['table_header']), 'bold'), # 10
                    bg_color=c['table_header_bg'],
                    fg_color=c['table_header_bg'],
                    text_color=c['table_header_fg'],
                    corner_radius=0,height=0
                )
                lbl.grid(row=0, column=col, sticky='nsew', padx=1, pady=1,
                        ipadx=self._scale_tag(10/15), ipady=self._scale_tag(5/15)
                        )
            lbl.bind("<MouseWheel>", forward_scroll)
            lbl.bind("<Button-4>", forward_scroll)
            lbl.bind("<Button-5>", forward_scroll)
            all_widgets.append((lbl, 'header'))

        for row_idx, row in enumerate(rows):
            role = 'alt' if row_idx % 2 == 1 else 'cell'
            for col_idx in range(len(headers)):
                cell_text = table_text(row[col_idx]) if col_idx < len(row) else ""
                cell_text = re.sub(r'<br\s*/?>', '\n', cell_text, flags=re.IGNORECASE)                
                bg = c['table_row_alt_bg'] if role == 'alt' else c['table_cell_bg']
                if self._use_tk:
                    lbl = tk.Label(
                        table_frame, text=cell_text,
                        font=(self._fonts['table'], self._scale_tag(self._type_scale['table_cell'])), # 10
                        bg=bg, fg=c['table_cell_fg'],
                        padx=self._scale_tag(10/15), pady=self._scale_tag(5/15), relief='flat', anchor='nw',
                        justify='left', wraplength=round(self._apply_widget_scaling(500))
                    )
                    lbl.grid(row=row_idx+1, column=col_idx, sticky='nsew', padx=1, pady=1)
                else: 
                    lbl = ctk.CTkLabel(
                        table_frame, text=cell_text,
                        font=(self._fonts['table'], self._scale_tag(self._type_scale['table_cell'])), # 10
                        bg_color=bg,
                        fg_color=bg,
                        text_color=c['table_cell_fg'],
                        corner_radius=0,height=0,
                        anchor='nw', justify='left', wraplength=500
                    )
                    lbl.grid(row=row_idx+1, column=col_idx, sticky='nsew', padx=1, pady=1,
                            ipadx=self._scale_tag(10/15), ipady=self._scale_tag(5/15)
                            )
                lbl.bind("<MouseWheel>", forward_scroll)
                lbl.bind("<Button-4>", forward_scroll)
                lbl.bind("<Button-5>", forward_scroll)
                all_widgets.append((lbl, role))

        for col in range(len(headers)):
            table_frame.columnconfigure(col, weight=1)

        if self._use_tk:
            # Registra callback para atualização de tema ← novo
            def update_table_theme(new_mode=None, widgets=all_widgets, frame=table_frame):
                m = self._get_mode(new_mode)
                tc = self._theme_colors[m]
                frame.configure(bg=tc['table_border'])
                for lbl, role in widgets:
                    if role == 'header':
                        lbl.configure(bg=tc['table_header_bg'], fg=tc['table_header_fg'])
                    elif role == 'alt':
                        lbl.configure(bg=tc['table_row_alt_bg'], fg=tc['table_cell_fg'])
                    else:
                        lbl.configure(bg=tc['table_cell_bg'], fg=tc['table_cell_fg'])

            # registers callback for scale updates
            def update_table_scale(new_window_scale=None, new_widget_scale=None, widgets=all_widgets):
                # the scales are maintained internally
                for lbl, role in widgets:
                    if role == 'header':
                        lbl.configure(font=(self._fonts['table'], self._scale_tag(self._type_scale['table_header']), 'bold'),
                                    padx=self._scale_tag(10/15), pady=self._scale_tag(5/15)
                                    )
                    else:
                        lbl.configure(font=(self._fonts['table'], self._scale_tag(self._type_scale['table_cell'])),
                                    padx=self._scale_tag(10/15), pady=self._scale_tag(5/15),
                                    wraplength=round(self._apply_widget_scaling(500))
                                    )
                pass

            try:
                ctk.AppearanceModeTracker.add(update_table_theme, self)
                self._appearance_callbacks.append(update_table_theme)
            except Exception:
                pass

            try:
                # ctk.ScalingTracker.add_widget(update_table_scale, self)
                self._scaling_callbacks.append(update_table_scale)
            except Exception:
                pass

        self.insert(tk.END, '\n')
        # Adiciona um padx de 25 pixels garantindo assim que haja espaço para a scrollbar do CTkTextbox
        self._textbox.window_create(tk.END, window=table_frame, padx=25)
        self.insert(tk.END, '\n')

    # ──────────────────────────────────────────────
    #  Exemplo de uso
    # ──────────────────────────────────────────────

    def _insert_sample(self):
        sample = '''# Renderizador Markdown para Tkinter

Este é um **componente nativo** para visualizar *Markdown* em tempo real!

---

## Seção A — Formatação

- **Negrito** com `**texto**`
- *Itálico* com `*texto*`
- ~~Riscado~~ com `~~texto~~`
- `Código inline` com crases

## Seção B — Links

### Links externos
Acesse a documentação em [Python.org](https://python.org) e [CustomTkinter](https://github.com/TomSchimansky/CustomTkinter).

### Links internos (navegação)
- Ir para [Seção A](#seção-a--formatação)
- Ir para [Seção B](#seção-b--links)
- Ir para [Blocos de Código](#seção-c--blocos-de-código)
- Ir para [Tabela](#seção-d--tabela)

## Seção C — Blocos de Código

```python
def fibonacci(n):
    """Calcula o n-ésimo número de Fibonacci"""
    if n <= 1:
        return n
    return fibonacci(n-1) + fibonacci(n-2)

for i in range(10):
    print(f"F({i}) = {fibonacci(i)}")
```

```javascript
const fetchData = async (url) => {
    const response = await fetch(url);
    const data = await response.json();
    console.log("Dados recebidos:", data);
    return data;
};
```

## Seção D — Tabela

| Linguagem  | Tipo     | Popularidade |
|------------|----------|--------------|
| Python     | Dinâmica | ⭐⭐⭐⭐⭐ |
| JavaScript | Dinâmica | ⭐⭐⭐⭐⭐ |
| Rust       | Estática | ⭐⭐⭐⭐   |

## Seção E — Imagens

Veja como as imagens são renderizadas!

![Logo Python](https://www.python.org/static/community_logos/python-logo-master-v3-TM.png)

---

[Voltar ao início](#renderizador-markdown-para-tkinter)
'''
        self._render_markdown(sample)


# ──────────────────────────────────────────────────────────────
#  Demo standalone
# ──────────────────────────────────────────────────────────────

if __name__ == "__main__":
    ctk.set_appearance_mode("dark")
    ctk.set_default_color_theme("blue")

    root = ctk.CTk()
    root.title("CTkMarkdown Demo")
    root.geometry("800x700")

    def toggle_theme():
        mode = ctk.get_appearance_mode()
        ctk.set_appearance_mode("light" if mode == "Dark" else "dark")

    toolbar = ctk.CTkFrame(root, height=40)
    toolbar.pack(fill=tk.X, padx=10, pady=(10, 0))

    ctk.CTkButton(toolbar, text="Alternar Tema", command=toggle_theme, width=140).pack(
        side=tk.LEFT, padx=8, pady=6
    )

    md = CTkMarkdown(root, wrap='word', border_width=0)
    md.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)
    md._insert_sample()

    root.mainloop()
