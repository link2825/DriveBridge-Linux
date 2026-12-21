"""Illustrated onboarding for the Personal Google Drive setup."""

from dataclasses import dataclass
from pathlib import Path

import gi

gi.require_version('Gtk', '3.0')
gi.require_version('GdkPixbuf', '2.0')
from gi.repository import GdkPixbuf, GLib, Gtk


@dataclass(frozen=True)
class Step:
    image: str
    title: str
    instructions: tuple[str, ...]
    check: str
    image_description: str


STEPS = (
    Step('04-personal', 'Crea tu cliente Personal', (
         'Pulsa «Abrir modo Personal». Si Google te pide iniciar sesión, usa la cuenta de tus archivos de Drive.',
         'En la página «Incorporación del modo personal», busca «Seleccionar proyecto». Si ya aparece «Crear un proyecto nuevo», déjalo seleccionado.',
         'Abre «Tipo de aplicación» y elige «App de escritorio».',
         'En el campo obligatorio «Nombre», deja personal-mode-app si ya aparece o escribe un nombre para identificar el cliente.',
         'Debajo del formulario, lee las condiciones. Si estás de acuerdo, marca la casilla y pulsa «Continuar».',
         ),
         'Cuando Google confirme que creó el cliente OAuth, vuelve a esta guía y pulsa «Siguiente».',
         'En Incorporación del modo personal, Seleccionar proyecto muestra Crear un proyecto nuevo y Tipo de aplicación muestra App de escritorio.'),
    Step('05-descargar', 'Descarga el archivo JSON', (
         'En la confirmación del navegador, pulsa «Descargar JSON». Si está en inglés, verás «Download JSON».',
         'Guarda el archivo en «Descargas» si el navegador te pide una ubicación.',
         'Vuelve a GDrive Linux y pulsa «Siguiente».',
         ),
         'En Descargas debe quedar un archivo que termina en .json. Guárdalo en privado.',
         'Confirmación de cliente OAuth creado con el botón Descargar JSON resaltado.'),
    Step('06-importar', 'Importa el JSON en GDrive Linux', (
         'Pulsa «Elegir archivo JSON».',
         'En la ventana «Selecciona el JSON de Google Cloud», abre «Descargas».',
         'Selecciona el archivo .json que acabas de guardar y pulsa «Importar».',
         ),
         'Cuando se cargue el archivo, la guía avanzará a «Abre la biblioteca de Google Drive API».',
         'Selector de archivos abierto en Descargas, con un JSON ficticio seleccionado.'),
    Step('07-abrir-api', 'Abre la biblioteca de Google Drive API', (
         'Pulsa «Abrir Google Drive API».',
         'En el navegador, comprueba que la página diga «Google Drive API» y que el proyecto seleccionado sea el de tu cliente.',
         ),
         'La guía avanzará a «Habilita Google Drive API» cuando se abra el navegador.',
         'Cuentas con Habilitar API resaltado en el tercer paso.'),
    Step('08-habilitar-api', 'Habilita Google Drive API', (
         'En la guía de GDrive Linux, pulsa «Abrir Google Drive API» si el navegador sigue en «Clientes» u otra página.',
         'En la pestaña «Google Drive API», pulsa «Habilitar». Si la API ya está habilitada, pasa al punto 3.',
         'Vuelve a GDrive Linux y pulsa «Siguiente».',
         ),
         'En el navegador, la página debe indicar que la API está habilitada.',
         'Esquema de la ficha Google Drive API con el botón Habilitar resaltado.'),
    Step('09-autorizar', 'Ponle nombre a tu conexión', (
         'Pulsa «Ir a Cuentas».',
         'En «Nombre de la conexión», deja GoogleDrive o escribe un nombre como DrivePersonal.',
         'Pulsa «Autorizar en Google».',
         ),
         'La guía queda arriba de Cuentas. Cuando se abra Google, mostrará «Elige tu cuenta y da permiso».',
         'Cuentas con el nombre de ejemplo DrivePersonal y Autorizar en Google resaltado.'),
    Step('10-permisos', 'Elige tu cuenta y da permiso', (
         'En el navegador, elige la misma cuenta con la que creaste el cliente.',
         'Revisa el acceso que solicita Google y pulsa «Continuar» si estás de acuerdo.',
         'Cuando el navegador muestre «Success!», vuelve a GDrive Linux.',
         ),
         'Si el navegador no se abre, pulsa «Abrir enlace de autorización» en Cuentas cuando aparezca.',
         'Esquema del consentimiento de Google con la cuenta ficticia alex@example.com.'),
    Step('15-tipo-unidad', 'Responde el tipo de unidad si se solicita', (
         'Si aparece «Tipo de unidad de Google Drive», elige «Mi unidad personal» para tus archivos de Drive.',
         'Elige «Unidad compartida de Workspace» solo si vas a usar una unidad compartida de tu organización.',
         'Si el diálogo no aparece, espera a que la app compruebe el acceso.',
         ),
         '«Success!» en el navegador confirma que Google devolvió el permiso. GDrive Linux confirma el acceso con «Cuenta autorizada».',
         'Diálogo de tipo de unidad con dos opciones en español y la opción de cancelar.'),
    Step('11-cuenta', 'Comprueba que la cuenta está autorizada', (
         'Pulsa «Ir a Cuentas» y espera el mensaje «Cuenta autorizada».',
         'Pulsa «Ir a Montaje» en Cuentas.',
         'En «Conexión de Google Drive», comprueba que esté seleccionada la que acabas de autorizar.',
         ),
         'Si en Cuentas aparece «Verificar acceso», comprueba que habilitaste la API y pulsa ese botón.',
         'Cuenta autorizada e Ir a Montaje resaltado.'),
    Step('12-montar', 'Monta la unidad', (
         'Pulsa «Ir a Montaje» en la guía.',
         'En Montaje, pulsa «Instalar y montar».',
         'Espera a que «Estado del montaje» muestre «Montado» y pulsa «Abrir Google Drive».',
         ),
         'Si el estado no cambia, pulsa «Consultar estado» y revisa «Actividad».',
         'Montaje con la conexión ficticia DrivePersonal, el botón Instalar y montar y el estado Montado.'),
    Step('13-archivo', 'Abre un archivo que ya tengas en Drive', (
         'Si todavía no tienes abierto el explorador, ve a «Montaje» y pulsa «Abrir Google Drive».',
         'En el explorador, abre una foto, un PDF o un texto que ya exista en tu Drive.',
         'Comprueba que puedes ver el contenido del archivo que abriste.',
         ),
         '«Receta.txt» es el archivo del ejemplo. Si tu archivo falla, prueba con otro y revisa «Actividad».',
         'El explorador muestra la carpeta DrivePersonal y el archivo ficticio Receta.txt junto a su contenido.'),
    Step('14-arranque', 'Déjalo listo para el próximo inicio de sesión', (
         'Pulsa «Ir a Inicio».',
         'Selecciona la conexión en «Cuenta» y activa «Conexión automática de esta cuenta» si está apagada.',
         'En tu próximo inicio de sesión de Ubuntu, espera a que aparezca «Montado» y abre un archivo de nuevo.',
         ),
         'En «Cuentas», pulsa «Volver a la guía» junto a «Conectar una cuenta» para retomar este paso.',
         'Inicio con el interruptor Conexión automática de esta cuenta activado.'),
)



class VisualGuide(Gtk.Box):
    def __init__(self, actions, back, finish):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=8, border_width=12)
        self.actions = actions
        self.finish = finish
        self.get_style_context().add_class('drivebridge-card')

        heading_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        self.pack_start(heading_row, False, False, 0)
        heading = Gtk.Label(xalign=0)
        heading.set_markup('<b>Guía visual</b>')
        heading_row.pack_start(heading, False, False, 0)
        self.selector = Gtk.ComboBoxText()
        self.selector.get_accessible().set_name('Seleccionar un paso de la guía')
        for index, step in enumerate(STEPS, 1):
            self.selector.append_text(f'{index}. {step.title}')
        heading_row.pack_start(self.selector, True, True, 0)
        self.back = Gtk.Button(label='Ocultar guía')
        self.back.connect('clicked', lambda _button: back())
        heading_row.pack_end(self.back, False, False, 0)

        self.scroll = Gtk.ScrolledWindow()
        self.scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.scroll.set_min_content_height(96)
        self.scroll.set_max_content_height(175)
        self.scroll.set_propagate_natural_height(True)
        self.pack_start(self.scroll, False, False, 0)
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, border_width=4)
        self.scroll.add(body)
        self.title_label = self.add_label(body)
        self.instruction = self.add_label(body)
        self.check = self.add_label(body)
        self.illustration = Gtk.Expander(label='Ver ilustración con datos ficticios')
        body.pack_start(self.illustration, False, False, 0)
        self.picture = Gtk.Image()
        self.picture.set_halign(Gtk.Align.CENTER)
        self.illustration.add(self.picture)

        nav = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.pack_start(nav, False, False, 0)
        self.action = Gtk.Button(no_show_all=True)
        self.action.get_style_context().add_class('suggested-action')
        self.action.connect('clicked', self.run_step_action)
        nav.pack_start(self.action, False, False, 0)
        self.progress = Gtk.Label()
        nav.pack_start(self.progress, True, True, 0)
        self.next = Gtk.Button(label='Siguiente')
        self.next.connect('clicked', self.go_forward)
        nav.pack_end(self.next, False, False, 0)
        self.previous = Gtk.Button(label='Anterior')
        self.previous.connect('clicked', lambda _button: self.move(-1))
        nav.pack_end(self.previous, False, False, 0)

        root = Path(__file__).resolve().parent
        local_images = root / 'docs' / 'guia-visual'
        packaged_images = root.parent.parent / 'share' / 'doc' / 'gdrivebridge-linux' / 'docs' / 'guia-visual'
        self.images = local_images if local_images.is_dir() else packaged_images
        self.selector.connect('changed', self.show_step)
        self.selector.set_active(0)

    @staticmethod
    def add_label(parent):
        label = Gtk.Label(xalign=0, wrap=True, max_width_chars=76)
        parent.pack_start(label, False, False, 0)
        return label

    def move(self, offset):
        self.selector.set_active(self.selector.get_active() + offset)

    def follow_authorization(self, image):
        stages = ('09-autorizar', '10-permisos', '15-tipo-unidad', '11-cuenta')
        if STEPS[self.selector.get_active()].image in stages:
            index = next(index for index, step in enumerate(STEPS) if step.image == image)
            self.selector.set_active(index)

    def go_forward(self, _button):
        if self.selector.get_active() == len(STEPS) - 1:
            self.finish()
        else:
            self.move(1)

    def run_step_action(self, _button):
        step = STEPS[self.selector.get_active()]
        action = self.actions.get(step.image)
        if action is not None:
            action[1]()

    def show_step(self, selector):
        index = selector.get_active()
        step = STEPS[index]
        self.title_label.set_markup(f'<span size="x-large" weight="bold">{GLib.markup_escape_text(step.title)}</span>')
        try:
            pixbuf = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(self.images / (step.image + '.svg')),
                                                              520, -1, True)
            self.picture.set_from_pixbuf(pixbuf)
            description = step.image_description
        except GLib.Error:
            self.picture.set_from_icon_name('image-missing', Gtk.IconSize.DIALOG)
            description = 'Ilustración no disponible. El paso se explica a continuación.'
        self.picture.get_accessible().set_description(description)
        self.instruction.set_markup('\n'.join(
            f'<b>{number}.</b> {GLib.markup_escape_text(instruction)}'
            for number, instruction in enumerate(step.instructions, 1)
        ))
        action = self.actions.get(step.image)
        self.action.set_label(action[0] if action else '')
        self.action.set_visible(action is not None)
        self.check.set_markup('<b>Cómo comprobarlo</b>\n' + GLib.markup_escape_text(step.check))
        self.previous.set_sensitive(index > 0)
        self.progress.set_text(f'Paso {index + 1} de {len(STEPS)}')
        self.next.set_label('Terminar' if index == len(STEPS) - 1 else 'Siguiente')
        self.illustration.set_expanded(False)
        self.scroll.get_vadjustment().set_value(0)
