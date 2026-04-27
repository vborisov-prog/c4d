import c4d
from c4d import plugins

PLUGIN_ID = 1069991  # Replace with your unique PluginCafe ID in production.
PLUGIN_NAME = "RS Textures -> Standard Bitmap"

# Commonly used Redshift texture parameter IDs across versions.
_RS_FILENAME_PARAM_IDS = (
    1000,  # Some RS texture nodes use the first parameter as filename.
    1001,
    1036765,  # Observed in several RS builds.
    11000,
)


def iter_shaders(root_shader: c4d.BaseShader):
    shader = root_shader
    while shader:
        yield shader
        child = shader.GetDown()
        if child:
            for nested in iter_shaders(child):
                yield nested
        shader = shader.GetNext()


def iter_material_shaders(material: c4d.BaseMaterial):
    shader = material.GetFirstShader()
    while shader:
        yield shader
        child = shader.GetDown()
        if child:
            for nested in iter_shaders(child):
                yield nested
        shader = shader.GetNext()


def is_redshift_texture_shader(shader: c4d.BaseShader) -> bool:
    plugin = plugins.FindPlugin(shader.GetType(), c4d.PLUGINTYPE_SHADER)
    plugin_name = plugin.GetName().lower() if plugin else ""
    shader_name = shader.GetName().lower()

    haystack = f"{plugin_name} {shader_name}"
    return "redshift" in haystack and ("texture" in haystack or "bitmap" in haystack)


def get_filename_from_shader(shader: c4d.BaseShader) -> str:
    # Try known constants first (if present in the current C4D/RS build).
    constant_candidates = [
        getattr(c4d, "REDSHIFT_SHADER_TEXTURESAMPLER_TEX0", None),
        getattr(c4d, "REDSHIFT_SHADER_TEXTURE_PATH", None),
    ]

    for param_id in constant_candidates + list(_RS_FILENAME_PARAM_IDS):
        if not param_id:
            continue
        try:
            value = shader[c4d.DescID(c4d.DescLevel(int(param_id)))]
        except Exception:
            try:
                value = shader[int(param_id)]
            except Exception:
                value = None

        if isinstance(value, str) and value:
            return value

    # Best effort fallback: inspect first-level description entries and pick first non-empty string.
    description = shader.GetDescription(c4d.DESCFLAGS_DESC_0)
    if description:
        for bc, descid, _ in description:
            try:
                value = shader.GetParameter(descid, c4d.DESCFLAGS_GET_0)
            except Exception:
                continue
            if isinstance(value, str) and value:
                return value

    return ""


def replace_links(owner: c4d.BaseList2D, old_shader: c4d.BaseShader, new_shader: c4d.BaseShader) -> bool:
    changed = False
    description = owner.GetDescription(c4d.DESCFLAGS_DESC_0)
    if not description:
        return False

    for bc, descid, _ in description:
        try:
            value = owner.GetParameter(descid, c4d.DESCFLAGS_GET_0)
        except Exception:
            continue

        if value is old_shader:
            owner.SetParameter(descid, new_shader, c4d.DESCFLAGS_SET_0)
            changed = True

    return changed


def convert_material(material: c4d.BaseMaterial) -> int:
    converted = 0
    shaders = list(iter_material_shaders(material))
    owners = [material] + shaders

    for shader in shaders:
        if not is_redshift_texture_shader(shader):
            continue

        filename = get_filename_from_shader(shader)
        if not filename:
            continue

        bitmap = c4d.BaseShader(c4d.Xbitmap)
        if bitmap is None:
            continue

        bitmap[c4d.BITMAPSHADER_FILENAME] = filename
        bitmap.SetName(f"Bitmap - {shader.GetName()}")

        material.InsertShader(bitmap)

        local_change = False
        for owner in owners:
            if owner is bitmap:
                continue
            if replace_links(owner, shader, bitmap):
                local_change = True

        if local_change:
            converted += 1
            shader.Remove()
        else:
            bitmap.Remove()

    if converted:
        material.Message(c4d.MSG_UPDATE)
        material.Update(True, True)

    return converted


class ConvertRedshiftTexturesCommand(plugins.CommandData):
    def Execute(self, doc: c4d.documents.BaseDocument) -> bool:
        if doc is None:
            return False

        doc.StartUndo()
        try:
            total = 0
            mat = doc.GetFirstMaterial()
            while mat:
                next_mat = mat.GetNext()
                converted = convert_material(mat)
                if converted:
                    total += converted
                    doc.AddUndo(c4d.UNDOTYPE_CHANGE, mat)
                mat = next_mat
        finally:
            doc.EndUndo()

        c4d.EventAdd()
        c4d.gui.MessageDialog(f"Done. Converted textures: {total}")
        return True


if __name__ == "__main__":
    plugins.RegisterCommandPlugin(
        id=PLUGIN_ID,
        str=PLUGIN_NAME,
        info=0,
        help="Converts Redshift texture shaders to Standard Bitmap shaders in all materials.",
        dat=ConvertRedshiftTexturesCommand(),
        icon=None,
    )
