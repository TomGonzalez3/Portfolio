# El Aula — portafolio

Un aula que se recorre. Ocho tomas: el pizarrón, el escritorio, el estante, los
casilleros, el caballete, el patio, la mochila y el aula misma.

Bilingüe, inglés por defecto, con un botón abajo para pasar a español.

## Editar el contenido

Todo el texto visible vive en **`contenido.json`**. No hay que tocar HTML ni CSS
para cambiar una palabra, agregar un proyecto o sumar una tecnología al estante.

```bash
python build-prototipo.py
```

Eso lee `contenido.json` y los artboards `*V3.dc.html`, y escribe la página.

El build **falla a propósito** si algo no cierra: un proyecto que apunta a un
libro que no existe, un libro sin lomo en el estante, o un texto de un artboard
que dejó de coincidir. Es preferible a publicar una página a medio traducir.

## Salidas del build

| archivo | para qué |
|---|---|
| `index.html` | documento completo, con doctype. Es el que se publica. |
| `aula-prototipo.html` | el mismo contenido sin envoltorio, para hosts que ponen el suyo. |

La diferencia importa: sin `<!doctype html>` el navegador entra en quirks mode y
le cambia el modelo de cajas a todo el layout.

## Publicar en GitHub Pages

Una sola vez:

```bash
git init -b main
git add .
git commit -m "El aula"
git remote add origin git@github.com:USUARIO/REPO.git
git push -u origin main
```

Después, en el repo: **Settings → Pages → Source: GitHub Actions**.

De ahí en más cada push a `main` reconstruye y republica solo. El sitio queda en
`https://USUARIO.github.io/REPO/`.

Si el repo se llama `USUARIO.github.io`, la URL es directamente `https://USUARIO.github.io/`.

### Dominio propio

Poné el dominio en Settings → Pages → Custom domain, y en tu proveedor de DNS
un `CNAME` apuntando a `USUARIO.github.io`. El certificado HTTPS lo emite
GitHub solo.

## Cómo está armado

Cada toma es un artboard `.dc.html` independiente. El build les renombra los
keyframes y les prefija los selectores con el id de su escena, así los ocho
pueden convivir en una página sin pisarse. `contenido.json` entra por encima:
cada string traducible sale del artboard y vuelve envuelto en un `<span>` que la
página puede volver a traducir en caliente.

El caballete no persiste nada: ni servidor, ni `localStorage`, ni
`sessionStorage`. Al recargar, la hoja vuelve en blanco.
