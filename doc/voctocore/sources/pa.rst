PulseAudio sources
==================

``kind = pa`` — captures audio from a PulseAudio device. This source is
audio-only; pair it with a video-only source such as :doc:`v4l2` or
:doc:`rpicam` when you need both.

Configuration options
---------------------

``device``
   PulseAudio source or monitor name. Default: ``auto``.

   Use ``pactl list sources short`` to list available devices. Monitor
   sources (e.g. ``alsa_output.*.monitor``) can be used to capture the
   output of a playback device.

   Example: ``alsa_output.usb-Logitech_Headset-00.analog-stereo.monitor``

``provide_clock``
   Let the PulseAudio source provide the pipeline clock. Default: ``false``.

   Keep this off so the source follows voctocore's system clock. That is
   what prevents the source from slowly drifting against other audio
   sources in the mixer.

``slave_method``
   How the source follows the pipeline clock when ``provide_clock = false``.
   Default: ``resample``.

   ``resample`` continuously resamples the captured audio to the pipeline
   clock and is the recommended value for a mixer. The other accepted
   values are ``skew``, ``re-timestamp`` and ``none``.

Example
-------

.. code-block:: ini

   [mix]
   sources = cam1,headset

   [source.headset]
   kind = pa
   device = alsa_output.usb-Logitech_Headset-00.analog-stereo.monitor

.. seealso::
   :ref:`common-source-attributes` for the ``scan`` and ``volume`` attributes that apply to all source kinds.
