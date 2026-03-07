Favicon (Rebranding)
=======
> [!NOTE]
> This is a new version of the original hass-favicon, huge shoutout to @thomasloven for the original version and @snuffy2 for the major improvements.

# Features
- Change the favicon 
- Change the title
<img width="296" height="41" alt="image" src="https://github.com/user-attachments/assets/770225f0-2470-4c0d-8b7b-da09716b13ea" />

- Change the shortcut on either iOs or Android when you save the interface to your home screen
<img width="132" height="170" alt="Screenshot_2026-03-06-16-46-47-929_com miui home" src="https://github.com/user-attachments/assets/6ba6ceea-da98-47a0-a7d6-0bfab883fdb4" />

- Change the splash screen
    - This also sets the splash icon on the sidebar and on the auth page

| Splash Screen  | Sidebar | Auth page |
| ------------- | ------------- | ------------- |
| <img width="574" height="610" alt="image" src="https://github.com/user-attachments/assets/97ae46e0-f65f-4c4f-8f5f-7d0fd5d8b5fd" /> | <img width="322" height="60" alt="image" src="https://github.com/user-attachments/assets/3e6e358d-2586-4261-a98f-962c062e38c9" /> | <img width="480" height="247" alt="image" src="https://github.com/user-attachments/assets/a3cf0822-45d7-481f-b94c-f691c82d8bc5" />  |

# Installation instructions
*  Go to HACS
*  Add as a Custom Repository: https://github.com/MelchMwoan/hass-favicon
*  Download `hass-favicon (MelchMwoan)`
*  Restart Home Assistant
*  Get some icons
    *  There are some nice ones available [here](https://github.com/home-assistant/iOS/tree/master/icons/Alternates)
    *  You can generate favicons from them using an online tool, such as [this one](https://realfavicongenerator.net/).
*  Put your icons in e.g. `<your config dir>/www/favicons/`. Note that `<your config dir>/www/` translates to `/local/` for the Icon path.
*  If you created `<your config dir>/www/` you need to restart Home Assistant once before any icons will be found.

## About the icons
`hass-favicon` will scan the specified directory and automatically apply icons when found based on their filename. There are four types of icons, and it's important that you get the filenames correct.
*  `favicon.ico` - The icon which is displayed on the browser tab and in the bookmark menu
*  `favicon-apple-<anything>.png` - The icon which is displayed if you save your interface to the home screen of your iDevice.
*  `favicon-<size>x<size>.png` - Used by android devices. `<size>` indicates the icon size in pixels, e.g. `favicon-1024x1024.png`.
*  `favicon-splash-<anything>.png` - The icon which replaces the default HA logo in the splash screen

> [!WARNING]
> After changing the icons, make sure you reload the integration and hard refresh your browser (Ctrl + F5) to see the changes. You might also need to clear the cache of your browser to get the new icons.

### Disabling icons
This version supports disabling the overrides simply by disabling the integration. However existing shortcuts on either iOS or Android will still show the old icons until you remove and re-add them. This is a limitation of the platforms and not something that can be fixed by this integration.

## Add Integration
[![Open your Home Assistant instance and install hass-favicon.](https://my.home-assistant.io/badges/brand.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=favicon)

OR 
*  Go to your Home Assistant configuration and to Integrations
*  Add a "Favicon" integration

-----

*  Enter your wanted title and the path to your icons. E.g. `Icon path: /local/favicons/`
*  Press submit
*  Refresh the page. Make sure to clear the cache of your browser to get the new icons.

![integration](https://user-images.githubusercontent.com/1299821/65991117-1d068900-e48d-11e9-9002-f2253fafa190.gif)

### Options
*  `title` - The title to display at the top of the window or browser tab.
*  `icon_path:` - The path (frontend path) of the directory containing your icons.

![](https://user-images.githubusercontent.com/1299821/62975899-c29d6480-be1b-11e9-9b6b-9d160ef8b439.jpg)
